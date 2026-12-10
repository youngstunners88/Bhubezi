#!/usr/bin/env python3
"""Ship a pull request under the owner's standing rule (CLAUDE.md): merge only when clear.

    python3 ops/scripts/ship.py 4              # wait, merge if clear, deploy, check production
    python3 ops/scripts/ship.py 4 --dry-run    # wait and judge, but never merge

Clear means, on the PR's current head commit:
  - every check run has finished and passed, including the GitHub Actions jobs
    `backend` and `frontend` (ruff, pytest, pip-audit, typecheck, eslint, build, npm audit);
  - the `Vercel` commit status (the preview deployment) is success;
  - the PR is open into main, has no merge conflict (mergeable_state "clean") and no
    review requesting changes.
Any red check stops at once. Anything still pending when --timeout runs out stops too.
It never merges over a red or pending check.

After the merge it waits until the production domain serves the merge commit (Vercel
API, READY), checks /api/health for "database":"ok", runs the journeys if the PR touches
user flows, lists new Sentry issues for the release, and prints a report.

Exit codes: 0 shipped and production passed (or --dry-run found it clear); 1 stopped
before merging (not clear); 2 merged but the production check failed (fix or revert now).
Needs `gh` (REST only), $VERCEL, and $SENTRY_TOKEN for Sentry.
"""

from __future__ import annotations

import argparse
import sys
import time

from bhubezi_ops import (
    Check,
    OpsError,
    deployment_sha,
    gh,
    gh_pages,
    log,
    print_checks,
    production_deployment,
    production_deployments_for,
    repo_slug,
    touches_user_flows,
)
from prod_check import prod_check

REQUIRED_CHECK_RUNS = (("github-actions", "backend"), ("github-actions", "frontend"))
REQUIRED_STATUSES = ("Vercel",)
PASSING = {"success", "neutral", "skipped"}
POLL_SECONDS = 20


class NotClear(Exception):
    """The PR is not clear to merge. The message says why."""


def judge_checks(repo: str, sha: str) -> tuple[str, list[str]]:
    """'green', 'red' or 'pending', with one line per check."""
    lines: list[str] = []
    red = pending = False
    seen = set()
    for run in gh_pages(f"repos/{repo}/commits/{sha}/check-runs"):
        app = (run.get("app") or {}).get("slug", "?")
        seen.add((app, run["name"]))
        if run["status"] != "completed":
            pending = True
            lines.append(f"pending  {run['name']} ({app}): {run['status']}")
        elif run.get("conclusion") in PASSING:
            lines.append(f"ok       {run['name']} ({app}): {run['conclusion']}")
        else:
            red = True
            lines.append(f"RED      {run['name']} ({app}): {run.get('conclusion')}  {run.get('html_url', '')}")
    for app, name in REQUIRED_CHECK_RUNS:
        if (app, name) not in seen:
            pending = True
            lines.append(f"pending  {name} ({app}): not started yet")

    statuses = {s["context"]: s for s in gh(f"repos/{repo}/commits/{sha}/status").get("statuses", [])}
    for context, s in statuses.items():
        if s["state"] == "success":
            lines.append(f"ok       {context} (status): {s.get('description', '')}")
        elif s["state"] == "pending":
            pending = True
            lines.append(f"pending  {context} (status): {s.get('description', '')}")
        else:
            red = True
            lines.append(f"RED      {context} (status): {s['state']} {s.get('description', '')}")
    for context in REQUIRED_STATUSES:
        if context not in statuses:
            pending = True
            lines.append(f"pending  {context} (status): not reported yet")
    return ("red" if red else "pending" if pending else "green"), lines


def wait_for_checks(repo: str, number: int, sha: str, timeout: float) -> list[str]:
    deadline = time.monotonic() + timeout
    while True:
        head = gh(f"repos/{repo}/pulls/{number}")["head"]["sha"]
        if head != sha:
            raise NotClear(f"the PR's head moved from {sha[:7]} to {head[:7]} while waiting; run ship again")
        verdict, lines = judge_checks(repo, sha)
        if verdict == "green":
            return lines
        if verdict == "red":
            raise NotClear("a check is red:\n    " + "\n    ".join(line for line in lines if line.startswith("RED")))
        if time.monotonic() > deadline:
            waiting = [line for line in lines if line.startswith("pending")]
            raise NotClear("checks still pending after the timeout:\n    " + "\n    ".join(waiting))
        log(f"  waiting: {sum(line.startswith('pending') for line in lines)} check(s) pending on {sha[:7]} ...")
        time.sleep(POLL_SECONDS)


def judge_mergeable(repo: str, number: int, sha: str) -> dict:
    """The PR must be open into main at `sha`, conflict-free, with no changes requested."""
    for _ in range(10):  # GitHub computes mergeability in the background
        pr = gh(f"repos/{repo}/pulls/{number}")
        if pr.get("mergeable") is not None:
            break
        time.sleep(3)
    if pr["state"] != "open" or pr.get("merged_at"):
        raise NotClear(f"the PR is {pr['state']}{' and merged' if pr.get('merged_at') else ''}")
    if pr["base"]["ref"] != "main":
        raise NotClear(f"the PR targets {pr['base']['ref']}, not main")
    if pr["head"]["sha"] != sha:
        raise NotClear(f"the PR's head moved to {pr['head']['sha'][:7]}; run ship again")
    if pr.get("mergeable") is not True:
        raise NotClear(f"GitHub says it cannot merge cleanly (mergeable={pr.get('mergeable')})")
    state = pr.get("mergeable_state")
    if state not in ("clean", "draft", "has_hooks"):
        raise NotClear(f"mergeable_state is '{state}' (needs 'clean')")

    latest: dict[str, str] = {}
    for review in gh_pages(f"repos/{repo}/pulls/{number}/reviews"):
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[review["user"]["login"]] = review["state"]
    blockers = [who for who, state in latest.items() if state == "CHANGES_REQUESTED"]
    if blockers:
        raise NotClear(f"changes requested by {', '.join(blockers)}")
    return pr


def mark_ready(repo: str, number: int) -> None:
    """A draft can't be merged. REST only: this endpoint exists in Claude cloud sessions."""
    try:
        gh(f"repos/{repo}/pulls/{number}/ccr/ready_for_review", method="POST")
    except OpsError as error:
        raise NotClear(f"the PR is a draft and could not be marked ready ({error}); mark it ready, then rerun") from None


def wait_for_production(sha: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        deployments = production_deployments_for(sha)
        states = [d.get("readyState") or d.get("state") for d in deployments]
        if any(s in ("ERROR", "CANCELED") for s in states) and "READY" not in states:
            raise OpsError(f"the production deployment of {sha[:7]} ended {states}")
        if "READY" in states:
            live = production_deployment()
            if deployment_sha(live) == sha and live.get("readyState") == "READY":
                return live
        if time.monotonic() > deadline:
            raise OpsError(f"production did not serve {sha[:7]} in time (deployments: {states or 'none yet'})")
        log(f"  waiting for production to serve {sha[:7]} ({', '.join(states) or 'not started'}) ...")
        time.sleep(POLL_SECONDS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pr", type=int, help="pull request number")
    parser.add_argument("--dry-run", action="store_true", help="judge only; never merge")
    parser.add_argument("--timeout", type=float, default=30, help="minutes to wait for checks (default 30)")
    parser.add_argument(
        "--journeys",
        choices=("auto", "always", "never"),
        default="auto",
        help="run the journeys after deploy: auto = only if the PR touches user flows",
    )
    args = parser.parse_args()
    repo = repo_slug()

    pr = gh(f"repos/{repo}/pulls/{args.pr}")
    sha, url = pr["head"]["sha"], pr["html_url"]
    log(f"Shipping {repo}#{args.pr} at {sha[:7]}: {pr['title']}\n{url}")
    files = [f["filename"] for f in gh_pages(f"repos/{repo}/pulls/{args.pr}/files")]
    flows = touches_user_flows(files)

    # ---- 1. Is it clear? Stop on anything red or pending.
    try:
        check_lines = wait_for_checks(repo, args.pr, sha, args.timeout * 60)
        pr = judge_mergeable(repo, args.pr, sha)
        verdict, check_lines = judge_checks(repo, sha)  # once more, right before merging
        if verdict != "green":
            raise NotClear(f"checks changed to {verdict} at the last moment")
    except NotClear as reason:
        log(f"\nNOT CLEAR, NOT MERGED: {reason}")
        return 1
    log("\nClear: all checks green, Vercel preview ready, no conflict, no changes requested.")
    for line in check_lines:
        log(f"    {line}")
    if args.dry_run:
        log(f"\nDRY RUN: would merge {repo}#{args.pr} at {sha[:7]} now. Not merged.")
        return 0

    # ---- 2. Merge at exactly the commit that was judged.
    try:
        if pr.get("draft"):
            mark_ready(repo, args.pr)
        merged = gh(
            f"repos/{repo}/pulls/{args.pr}/merge",
            method="PUT",
            fields={"merge_method": "merge", "sha": sha, "commit_title": f"{pr['title']} (#{args.pr})"},
        )
    except (NotClear, OpsError) as error:
        log(f"\nNOT MERGED: {error}")
        return 1
    merge_sha = merged["sha"]
    log(f"Merged as {merge_sha[:7]}. Waiting for the production deployment ...")

    # ---- 3. Production: deployment READY, health, journeys if user flows changed, Sentry.
    try:
        live = wait_for_production(merge_sha, 20 * 60)
        deploy = Check("deploy", True, f"production serves {merge_sha[:7]} ({live.get('id')}, READY)")
    except OpsError as error:
        deploy = Check("deploy", False, str(error))
    run_journeys = args.journeys == "always" or (args.journeys == "auto" and bool(flows))
    checks = [deploy, *prod_check(release=merge_sha, journeys=run_journeys)] if deploy.ok else [deploy]
    if not run_journeys:
        why = "no user-flow files changed" if args.journeys == "auto" else "--journeys never"
        checks = [c if c.name != "journeys" else Check("journeys", None, f"not run: {why}") for c in checks]

    ok = all(c.ok is not False for c in checks)
    log("")
    log(f"SHIP REPORT: {repo}#{args.pr}  {url}")
    log(
        f"  head {sha[:7]} → merge {merge_sha[:7]}; {len(files)} file(s) changed"
        f"{', user flows: ' + ', '.join(flows[:5]) if flows else ', no user-flow files'}"
    )
    print_checks(checks)
    if ok:
        log("SHIPPED: production passed its checks.")
        return 0
    log("PRODUCTION CHECK FAILED AFTER MERGE: tell the owner now, then fix forward or revert the merge commit.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
