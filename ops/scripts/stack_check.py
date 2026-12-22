#!/usr/bin/env python3
"""Check that a deployment serves Bhubezi the way vercel.json says it should.

    python3 ops/scripts/stack_check.py https://staging.example.co.za

Checks health, the app shell and its deep links, missing assets, compression, the 304 that
saves passengers' data, and every header rule in vercel.json, so ops/dokploy/nginx.conf
cannot drift from it. Read-only: it creates no accounts. CI runs it against the Docker
stack. Exit code 0 only if everything matches.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def fetch(url: str, **headers: str):
    request = urllib.request.Request(url, headers={k.replace("_", "-"): v for k, v in headers.items()})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def expected_headers(path: str) -> dict[str, str]:
    """The headers vercel.json gives this path. Later rules win, as on Vercel."""
    config = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    return {h["key"]: h["value"] for rule in config["headers"] if re.fullmatch(rule["source"], path) for h in rule["headers"]}


def stack_check(base: str) -> list[str]:
    problems: list[str] = []

    def expect(ok: bool, message: str) -> None:
        print(f"{'ok  ' if ok else 'FAIL'}  {message}")
        if not ok:
            problems.append(message)

    status, _, body = fetch(f"{base}/api/health")
    expect(status == 200 and json.loads(body).get("database") == "ok", "/api/health reports the database ok")

    status, _, shell = fetch(f"{base}/")
    expect(status == 200 and b'id="root"' in shell, "/ serves the app")
    status, _, deep = fetch(f"{base}/some/deep/link")
    expect(status == 200 and deep == shell, "a deep link serves the app")
    status, _, _ = fetch(f"{base}/assets/missing.js")
    expect(status == 404, "a missing asset is a 404, not the app")
    status, headers, _ = fetch(f"{base}/api/missing")
    expect(status == 404 and "json" in headers.get("Content-Type", ""), "an unknown /api path is the API's own 404")

    script = re.search(rb'src="(/assets/[^"]+\.js)"', shell)
    expect(script is not None, "the app shell loads a script from /assets")
    asset = script.group(1).decode() if script else "/assets/none.js"
    _, headers, _ = fetch(base + asset, Accept_Encoding="gzip")
    expect(headers.get("Content-Encoding") == "gzip", "scripts are compressed")

    for path in ("/", asset, "/sw.js", "/manifest.json", "/api/health"):
        _, headers, _ = fetch(base + path)
        label = "/assets/*.js" if path == asset else path
        for name, value in expected_headers(path).items():
            got = headers.get_all(name) or []
            expect(got == [value], f"{label} sends {name}" + ("" if got == [value] else f" (got {got})"))

    _, headers, _ = fetch(f"{base}/api/snapshot", Accept_Encoding="gzip")
    expect(headers.get("Content-Encoding") == "gzip", "snapshots are compressed")
    status, _, _ = fetch(f"{base}/api/snapshot", Accept_Encoding="gzip", If_None_Match=headers.get("ETag", ""))
    expect(status == 304, "an unchanged snapshot answers 304")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="the deployment's address")
    problems = stack_check(parser.parse_args().url.rstrip("/"))
    print(f"\nSTACK CHECK {'FAILED: ' + str(len(problems)) + ' problem(s)' if problems else 'PASSED'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
