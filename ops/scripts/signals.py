#!/usr/bin/env python3
"""Collect what went wrong, for a retro (one PR) or the weekly review (a time window).

    python3 ops/scripts/signals.py --pr 4        # one pull request
    python3 ops/scripts/signals.py --days 7      # the last week, across the repository

It prints Markdown with the facts: failed CI jobs and steps, failed Vercel deployments,
review comments, new Sentry issues and the learnings recorded in the window. It reads
only; it changes nothing. GitHub goes through `gh api` (REST); Sentry needs
$SENTRY_TOKEN (skipped with a note if it is missing).
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, datetime, timedelta

from bhubezi_ops import ROOT, OpsError, gh, gh_pages, repo_slug, sentry_issues

FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}


def failed_steps(repo: str, run_id: int) -> list[str]:
    jobs = gh(f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100").get("jobs", [])
    lines = []
    for job in jobs:
        if job.get("conclusion") in FAILED:
            steps = [s["name"] for s in job.get("steps", []) if s.get("conclusion") in FAILED]
            lines.append(f"{job['name']}: {', '.join(steps) or job['conclusion']}")
    return lines


def ci_failures_for_shas(repo: str, shas: list[str]) -> list[str]:
    out = []
    for sha in shas:
        for run in gh_pages(f"repos/{repo}/commits/{sha}/check-runs"):
            if run.get("conclusion") in FAILED:
                app = run.get("app", {}).get("slug")
                out.append(f"- `{sha[:7]}` {run['name']} ({app}): {run['conclusion']}  {run.get('html_url', '')}")
        status = gh(f"repos/{repo}/commits/{sha}/status")
        for s in status.get("statuses", []):
            if s.get("state") in ("failure", "error"):
                out.append(f"- `{sha[:7]}` {s['context']}: {s['state']} ({s.get('description', '')})")
    return out


def comments_for_pr(repo: str, number: int) -> list[str]:
    """Human review comments (bots such as vercel[bot] are left out)."""

    def human(item: dict) -> bool:
        return not item["user"]["login"].endswith("[bot]")

    out = []
    for review in filter(human, gh_pages(f"repos/{repo}/pulls/{number}/reviews")):
        if review.get("body") or review.get("state") == "CHANGES_REQUESTED":
            out.append(f"- review by {review['user']['login']} ({review['state']}): {one_line(review.get('body'))}")
    for c in filter(human, gh_pages(f"repos/{repo}/pulls/{number}/comments")):
        out.append(f"- on `{c.get('path')}` by {c['user']['login']}: {one_line(c.get('body'))}")
    for c in filter(human, gh_pages(f"repos/{repo}/issues/{number}/comments")):
        out.append(f"- comment by {c['user']['login']}: {one_line(c.get('body'))}")
    return out


def one_line(text: str | None, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def learnings_since(since: datetime) -> list[str]:
    path = ROOT / "ops" / "learnings.md"
    if not path.exists():
        return []
    out = []
    for match in re.finditer(r"^## (\d{4}-\d{2}-\d{2}): (.+)$", path.read_text(), re.M):
        if datetime.fromisoformat(match.group(1)).replace(tzinfo=UTC) >= since.replace(hour=0, minute=0, second=0, microsecond=0):
            out.append(f"- {match.group(1)}: {match.group(2)}")
    return out


def sentry_section(query: str) -> list[str]:
    try:
        issues = sentry_issues(query)
    except OpsError as error:
        return [f"- not checked: {error}"]
    return [
        f"- {i.get('shortId')} {i.get('title')} (events {i.get('count')}, first {i.get('firstSeen')}) {i.get('permalink')}" for i in issues
    ]


def section(title: str, lines: list[str]) -> None:
    print(f"\n## {title}\n")
    print("\n".join(lines) if lines else "- none")


def for_pr(repo: str, number: int) -> None:
    pr = gh(f"repos/{repo}/pulls/{number}")
    print(f"# Signals for {repo}#{number}: {pr['title']}")
    print(f"\n{pr['html_url']} — state {pr['state']}, merged {bool(pr.get('merged_at'))}, head `{pr['head']['sha'][:7]}`")
    shas = [c["sha"] for c in gh_pages(f"repos/{repo}/pulls/{number}/commits")]
    section("Failed checks on the PR's commits", ci_failures_for_shas(repo, shas))
    failed_runs = []
    for run in gh_pages(f"repos/{repo}/actions/runs?branch={pr['head']['ref']}"):
        if run.get("conclusion") in FAILED and run.get("head_sha") in shas:
            failed_runs += [f"- `{run['head_sha'][:7]}` {line}" for line in failed_steps(repo, run["id"])]
    section("Failed CI steps", failed_runs)
    section("Review comments", comments_for_pr(repo, number))
    if pr.get("merge_commit_sha") and pr.get("merged_at"):
        release = pr["merge_commit_sha"]
        section(f"New Sentry issues in release {release[:7]}", sentry_section(f"is:unresolved firstRelease:{release}"))


def for_window(repo: str, days: int) -> None:
    since = datetime.now(UTC) - timedelta(days=days)
    day = since.date().isoformat()
    print(f"# Signals for {repo}, the last {days} days (since {day})")
    runs = gh(f"repos/{repo}/actions/runs?created=%3E%3D{day}&per_page=100").get("workflow_runs", [])
    lines = []
    for run in runs:
        if run.get("conclusion") in FAILED:
            steps = failed_steps(repo, run["id"]) or [run["conclusion"]]
            lines += [f"- {run['created_at'][:10]} `{run['head_branch']}` `{run['head_sha'][:7]}` {s}  {run['html_url']}" for s in steps]
    section(f"Failed CI runs ({sum(r.get('conclusion') in FAILED for r in runs)} of {len(runs)})", lines)

    prs = [p for p in gh_pages(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc") if p["updated_at"] >= since.isoformat()[:19]]
    comment_lines = []
    for pr in prs:
        comments = comments_for_pr(repo, pr["number"])
        if comments:
            comment_lines.append(f"- **#{pr['number']} {pr['title']}**")
            comment_lines += ["  " + c for c in comments]
    section(f"Review comments on {len(prs)} PR(s) updated in the window", comment_lines)
    section(f"New Sentry issues (first seen in the last {days} days)", sentry_section(f"is:unresolved firstSeen:-{days}d"))
    section("Learnings recorded in the window (ops/learnings.md)", learnings_since(since))
    print("\nJourney results are not stored: run `python3 ops/scripts/prod_check.py` for today's.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pr", type=int, help="pull request number")
    group.add_argument("--days", type=int, help="look back this many days")
    args = parser.parse_args()
    repo = repo_slug()
    try:
        for_pr(repo, args.pr) if args.pr else for_window(repo, args.days)
    except OpsError as error:
        print(f"\nStopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
