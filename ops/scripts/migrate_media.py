#!/usr/bin/env python3
"""Move legacy media from MongoDB to the Blob store, one explicit step at a time.

    python3 ops/scripts/migrate_media.py                 # dry run: report what would move
    python3 ops/scripts/migrate_media.py --mode copy     # copy and verify (MongoDB keeps its copy)
    python3 ops/scripts/migrate_media.py --mode purge --yes   # delete verified MongoDB copies
    python3 ops/scripts/migrate_media.py --mode dry-run  # switch the API back to reporting only

The work happens inside the API (`backend/bhubezi_api/media_migration.py`), a small
verified batch per `/api/health` call. This script sets `MEDIA_MIGRATION` in Vercel
(production only), redeploys production so it takes effect, then calls `/api/health`
until the step is done and prints the report.

`copy` refuses to start when the legacy items exceed `--max-items` (default 1,500): on
the Hobby plan Blob includes 2,000 advanced operations a month, and every copy is one.
`purge` deletes production data: it runs only with `--yes`, after the owner confirmed it
(decision `media-storage`). Needs `VERCEL` (an API token) in the environment.
"""

from __future__ import annotations

import argparse
import sys
import time

from bhubezi_ops import (
    PRODUCTION_URL,
    VERCEL_API,
    VERCEL_PROJECT,
    VERCEL_TEAM,
    OpsError,
    http_json,
    production_deployment,
    vercel,
)

ENV_KEY = "MEDIA_MIGRATION"


def report() -> dict:
    status, body = http_json(f"{PRODUCTION_URL}/api/health", timeout=40)
    if status != 200 or not isinstance(body, dict):
        raise OpsError(f"/api/health answered {status}")
    if "media_migration" not in body:
        raise OpsError("/api/health has no media_migration report: is BLOB_READ_WRITE_TOKEN set in production?")
    return body["media_migration"]


def set_mode(mode: str) -> None:
    envs = vercel(f"/v10/projects/{VERCEL_PROJECT}/env").get("envs", [])
    existing = next((e for e in envs if e["key"] == ENV_KEY), None)
    base = f"{VERCEL_API}/v10/projects/{VERCEL_PROJECT}/env"
    if existing:
        url = f"{VERCEL_API}/v9/projects/{VERCEL_PROJECT}/env/{existing['id']}?teamId={VERCEL_TEAM}"
        status, body = http_json(
            url,
            token_env="VERCEL",
            method="PATCH",
            body={"value": mode, "target": ["production"]},
        )
    else:
        body_in = {
            "key": ENV_KEY,
            "value": mode,
            "type": "plain",
            "target": ["production"],
        }
        status, body = http_json(
            f"{base}?teamId={VERCEL_TEAM}",
            token_env="VERCEL",
            method="POST",
            body=body_in,
        )
    if status not in (200, 201):
        raise OpsError(f"setting {ENV_KEY} answered {status}: {str(body)[:200]}")


def redeploy() -> str:
    current = production_deployment()
    body = {
        "name": current.get("name", "bhubezi"),
        "deploymentId": current["uid"],
        "target": "production",
    }
    status, created = http_json(
        f"{VERCEL_API}/v13/deployments?teamId={VERCEL_TEAM}",
        token_env="VERCEL",
        method="POST",
        body=body,
    )
    if status not in (200, 201) or not isinstance(created, dict):
        raise OpsError(f"redeploy answered {status}: {str(created)[:200]}")
    uid = created["id"]
    for _ in range(90):
        state = vercel(f"/v13/deployments/{uid}").get("readyState")
        if state == "READY":
            return uid
        if state in ("ERROR", "CANCELED"):
            raise OpsError(f"redeploy {uid} ended {state}")
        time.sleep(10)
    raise OpsError(f"redeploy {uid} did not become ready")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=("dry-run", "copy", "purge"))
    parser.add_argument("--yes", action="store_true", help="needed for purge (owner confirmed)")
    parser.add_argument("--max-items", type=int, default=1500)
    args = parser.parse_args()
    try:
        before = report()
        print(f"now: {before}")
        if not args.mode:
            return 0
        if args.mode == "purge" and not args.yes:
            print("purge deletes the MongoDB copies: rerun with --yes once the owner has confirmed it.")
            return 1
        if args.mode == "copy" and before["legacy_items"] > args.max_items:
            print(
                f"STOP: {before['legacy_items']} legacy items exceed --max-items {args.max_items}"
                " (Hobby Blob includes 2,000 advanced operations a month)."
            )
            return 1
        if before["mode"] != args.mode:
            set_mode(args.mode)
            print(f"{ENV_KEY}={args.mode} set for production; redeploying ...")
            print(f"production redeployed: {redeploy()}")
        if args.mode == "dry-run":
            print(f"after: {report()}")
            return 0
        stalled = 0
        while True:
            step = report()
            print(f"  {step}")
            moved = step.get("copied", 0) + step.get("purged", 0)
            done = (
                step["verified_copies"] >= step["legacy_items"]
                if args.mode == "copy"
                else step["legacy_items"] == 0 or (not moved and "purged" in step)
            )
            if done:
                break
            stalled = 0 if moved else stalled + 1
            if stalled >= 3:
                print("No progress in three calls (the next batch may be ten minutes away); run again later.")
                return 1
            time.sleep(2)
        print(f"done: {report()}")
        return 0
    except OpsError as error:
        print(f"FAILED: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
