#!/usr/bin/env python3
"""Design check: the protected screens at 375×812, current build against the original.

    python3 ops/scripts/design_check.py              # build both, capture, compare
    python3 ops/scripts/design_check.py --no-build   # reuse frontend/dist
    python3 ops/scripts/design_check.py --accept     # record today's differences as accepted
                                                     # (only with the owner's approval)

"Original" is `app/` at commit deff43b. It is built once into .cache/design-check/original.
Both builds are served locally and screenshotted with the same data, clock and
randomness (ops/scripts/design-capture.mjs), then compared pixel by pixel with
ImageMagick at 2 % fuzz, as in AUDIT.md §5.

Each screen has an accepted-difference mask in ops/design-baseline/<screen>.png: the
pixels allowed to differ from the original, for the reasons in accepted.json. A pixel
that differs from the original outside its mask is a NEW difference, and any new
difference fails the check. The before | after | diff images land in
.cache/design-check/run/compare/ (and in docs/screenshots/ with --update-screenshots).

Needs: Node with `npm ci` done in frontend/, ImageMagick (`compare`, `convert`), git.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import socket
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bhubezi_ops import ROOT, log

ORIGINAL_COMMIT = "deff43b"
SCREENS = ("onboarding-1", "onboarding-2", "passenger", "driver", "marshal", "tavern", "leaderboard", "feedback")
FUZZ = "2%"
# Pixels around each accepted difference that may also change (anti-aliasing at its edges).
DILATE = "Disk:2"
CACHE = ROOT / ".cache" / "design-check"
BASELINE = ROOT / "ops" / "design-baseline"
NOW = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)  # 10:00 in Johannesburg


# ---------------------------------------------------------------------- shell


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        sys.stdout.write(result.stdout[-3000:] + result.stderr[-3000:])
        raise SystemExit(f"Command failed ({result.returncode}): {' '.join(cmd)}")
    return result


def require_tools() -> None:
    missing = [tool for tool in ("node", "npm", "npx", "git", "compare", "convert") if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"Missing tools: {', '.join(missing)}. ImageMagick provides compare and convert.")
    if not (ROOT / "frontend" / "node_modules" / "@playwright" / "test").exists():
        raise SystemExit("frontend/node_modules is missing: run `npm ci` in frontend/ first.")


# --------------------------------------------------------------------- builds


def build_original() -> Path:
    """app/ at deff43b, built once and cached (the commit never changes)."""
    folder = CACHE / "original"
    dist = folder / "dist"
    if (dist / "index.html").exists():
        log(f"Original build: cached in {dist.relative_to(ROOT)}")
        return dist
    log(f"Building the original (app/ at {ORIGINAL_COMMIT}) ...")
    shutil.rmtree(folder, ignore_errors=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", ORIGINAL_COMMIT, "app"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(CACHE)], input=archive.stdout, check=True)
    (CACHE / "app").rename(folder)
    run(["npm", "ci", "--no-audit", "--no-fund", "--loglevel=error"], cwd=folder)
    # vite only: the original's `tsc -b` step is not part of how it looks.
    run(["npx", "vite", "build", "--logLevel", "warn"], cwd=folder)
    return dist


def build_current(skip: bool) -> Path:
    dist = ROOT / "frontend" / "dist"
    if skip and (dist / "index.html").exists():
        log("Current build: reusing frontend/dist")
        return dist
    log("Building the current app (npm run build) ...")
    run(["npm", "run", "build"], cwd=ROOT / "frontend")
    return dist


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep the report readable
        pass


def serve(folder: Path) -> tuple[str, http.server.ThreadingHTTPServer]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    handler = functools.partial(_Quiet, directory=str(folder))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{port}", server


# ------------------------------------------------------------------- fixtures


def iso(minutes_ago: int) -> str:
    return (NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def fixtures() -> dict:
    """The original's in-memory demo data, in the API's shape, for the mocked /api."""
    sys.path.insert(0, str(ROOT / "backend"))
    from bhubezi_api.reference_data import RANKS, ROUTES  # plain data, no imports

    names = {rank_id: name for rank_id, name, *_ in RANKS}
    ranks = [{"id": i, "name": n, "location": loc, "category": c, "coords": {"x": x, "y": y}} for i, n, loc, c, x, y in RANKS]
    routes = [
        {
            "id": i,
            "originId": o,
            "destinationId": d,
            "fare": fare,
            "label": f"{names.get(o, o)} → {names.get(d, d)}",
            "path": [{"x": x, "y": y} for x, y in path],
        }
        for i, o, d, fare, path in ROUTES
    ]

    def person(pid: str, name: str, role: str, points: int, rating: float | None, reviews: int) -> dict:
        return {
            "id": pid,
            "name": name,
            "role": role,
            "points": points,
            "verified": True,
            "avatarUrl": None,
            "averageRating": rating,
            "reviewCount": reviews,
        }

    # The original Leaderboard's hard-coded drivers and "weekly" winners.
    leaderboard = [
        person("d1", "Baba Joe", "driver", 4500, 4.9, 124),
        person("d2", "Sipho X", "driver", 3800, 4.7, 0),
        person("d3", "Captain Bara", "driver", 3100, 4.8, 0),
        person("d4", "Malume Thabo", "driver", 2850, 4.6, 0),
        person("d5", "Skhokho Mike", "driver", 2600, 4.9, 0),
        person("m1", "Marshal Thabo", "marshal", 2400, 5.0, 210),
        person("p1", "Mama Nandi", "passenger", 1200, 4.8, 86),
    ]

    def me(role: str) -> dict:
        return {
            "id": f"me-{role}",
            "name": "Thabo",
            "phone": "0710000000",
            "role": role,
            "verified": role != "marshal",
            "verificationStatus": "approved" if role == "driver" else "not_submitted",
            "isAdmin": False,
            "isLegitimate": role != "marshal",
            "vouchesReceived": 0,
            "vouchesRequired": 3,
            "vehicle": {"brand": "TOYOTA QUANTUM", "color": "WHITE", "plate": None} if role == "driver" else None,
            "points": 0,
            "pointsLog": [],
            "currentRouteId": None,
            "occupancy": None,
            "onDuty": False,
            "avatarUrl": None,
            "createdAt": iso(1),
            "suspension": None,
            "age": 30,
            "gender": "FEMALE",
            "tripsCompleted": 0,
            "currentStreak": 1,
            "averageRating": None,
            "reviewCount": 0,
            # Has a recovery code, so the one-time "save your recovery code" prompt never covers a protected screen.
            "hasRecoveryCode": True,
        }

    snapshot = {
        "ranks": ranks,
        "routes": routes,
        "rankStatuses": [],
        "pings": [],
        "posts": [
            {
                "id": "1",
                "authorId": "u_jk",
                "authorName": "JoziKing",
                "isAnonymous": False,
                "content": "Bree Rank is moving sharp today! No queues for Bara.",
                "kind": "general",
                "imageUrl": None,
                "voiceNoteUrl": None,
                "washPhotoUrls": None,
                "likes": 24,
                "likedByMe": False,
                "createdAt": iso(30),
                "replies": [
                    {
                        "id": "r1",
                        "authorId": "bot",
                        "authorName": "Bhubezi Bot",
                        "content": "Sharp! Keep it moving, Boss.",
                        "createdAt": iso(25),
                    }
                ],
            }
        ],
        "faqs": [
            {
                "id": "1",
                "authorId": None,
                "question": "How much is the fare from Bree to Bara?",
                "answer": None,
                "answeredBy": None,
                "routeId": None,
                "verifiedBy": [],
                "verifiedByMe": False,
                "createdAt": iso(0),
            },
            {
                "id": "2",
                "authorId": None,
                "question": "Where is the best rank for Soweto taxis?",
                "answer": "Noord is best for Soweto, boss. Always moving.",
                "answeredBy": "Baba Joe",
                "routeId": None,
                "verifiedBy": [],
                "verifiedByMe": False,
                "createdAt": iso(0),
            },
        ],
        "suggestions": [
            {
                "id": "1",
                "userId": "system",
                "userName": "Bhubezi Bot",
                "content": "We need a dark mode for night trips!",
                "kind": "improve",
                "createdAt": iso(0),
            }
        ],
        "leaderboard": leaderboard,
        "me": None,
        "pendingDrivers": [],
        "pendingMarshals": [],
        # One recent traffic report: the original's traffic starts at MODERATE.
        "messages": [
            {
                "id": "t1",
                "senderId": "d1",
                "senderName": "Baba Joe",
                "role": "driver",
                "content": "Slow at the Noord robots",
                "channel": "drivers",
                "routeId": None,
                "rankTag": None,
                "isAlert": True,
                "alertType": "traffic",
                "createdAt": iso(5),
            }
        ],
        "marshals": [
            {
                "id": "marshal_1",
                "name": "Baba Joe",
                "rankId": "bree",
                "averageRating": 4.8,
                "reviewCount": 3,
                "isOnline": True,
                "verified": True,
            },
            {
                "id": "marshal_2",
                "name": "Sis Thuli",
                "rankId": "bree",
                "averageRating": 4.9,
                "reviewCount": 3,
                "isOnline": True,
                "verified": True,
            },
            {
                "id": "marshal_3",
                "name": "Malume John",
                "rankId": "noord",
                "averageRating": 4.7,
                "reviewCount": 3,
                "isOnline": True,
                "verified": True,
            },
            {
                "id": "marshal_4",
                "name": "Bra Peter",
                "rankId": "park-station",
                "averageRating": 4.6,
                "reviewCount": 3,
                "isOnline": False,
                "verified": True,
            },
        ],
        # The original's three "other taxis", at its coordinates.
        "activeDrivers": [
            {"id": "driver_1", "name": "Baba Joe", "position": {"x": 30, "y": 45}, "verified": True},
            {"id": "driver_2", "name": "Sis Thuli", "position": {"x": 55, "y": 60}, "verified": True},
            {"id": "driver_3", "name": "Malume John", "position": {"x": 70, "y": 35}, "verified": True},
        ],
    }
    return {
        "now": NOW.isoformat().replace("+00:00", "Z"),
        "name": "Thabo",
        "vehicle": {"brand": "TOYOTA QUANTUM", "color": "WHITE"},
        "snapshot": snapshot,
        "me": {role: me(role) for role in ("passenger", "driver", "marshal")},
    }


# -------------------------------------------------------------------- compare


def pixel_count(image: Path) -> int:
    """White pixels in a black/white mask."""
    out = run(["convert", str(image), "-colorspace", "Gray", "-threshold", "50%", "-format", "%[fx:round(mean*w*h)]", "info:"]).stdout
    return int(float(out.strip() or 0))


def diff_mask(before: Path, after: Path, out: Path) -> None:
    run(
        [
            "compare",
            "-fuzz",
            FUZZ,
            str(before),
            str(after),
            "-compose",
            "Src",
            "-highlight-color",
            "white",
            "-lowlight-color",
            "black",
            str(out),
        ],
        check=False,
    )  # exit 1 just means "they differ"


def compare_screen(screen: str, run_dir: Path, accept: bool) -> dict:
    before, after = run_dir / "original" / f"{screen}.png", run_dir / "current" / f"{screen}.png"
    compare_dir = run_dir / "compare"
    compare_dir.mkdir(exist_ok=True)
    if not before.exists() or not after.exists():
        return {"screen": screen, "ok": False, "note": "screenshot missing (capture failed)"}

    mask = compare_dir / f"{screen}.mask.png"
    diff_mask(before, after, mask)
    changed = pixel_count(mask)

    # The before | after | diff picture, laid out as in docs/screenshots/.
    diff = compare_dir / f"{screen}.diff.png"
    run(["compare", "-fuzz", FUZZ, str(before), str(after), str(diff)], check=False)
    gap = ["-size", "18x812", "xc:#888888"]
    run(["convert", str(before), *gap, str(after), *gap, str(diff), "+append", str(compare_dir / f"{screen}.png")])

    accepted = BASELINE / f"{screen}.png"
    if accept:
        BASELINE.mkdir(parents=True, exist_ok=True)
        run(["convert", str(mask), "-morphology", "Dilate", DILATE, str(accepted)])
    if not accepted.exists():
        return {"screen": screen, "ok": False, "changed": changed, "note": "no accepted mask (run --accept once)"}

    new = compare_dir / f"{screen}.new.png"
    # New = differs now AND not inside the accepted mask.
    run(["convert", str(mask), "(", str(accepted), "-negate", ")", "-compose", "Multiply", "-composite", str(new)])
    new_pixels = pixel_count(new)
    return {"screen": screen, "ok": new_pixels == 0, "changed": changed, "new": new_pixels}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-build", action="store_true", help="reuse frontend/dist instead of rebuilding")
    parser.add_argument("--accept", action="store_true", help="record today's differences as accepted (owner approval needed for new ones)")
    parser.add_argument("--update-screenshots", action="store_true", help="copy the before | after | diff images into docs/screenshots/")
    parser.add_argument("--only", help="comma-separated screens to check")
    args = parser.parse_args()

    require_tools()
    screens = [s for s in SCREENS if not args.only or s in args.only.split(",")]
    original, current = build_original(), build_current(args.no_build)

    run_dir = CACHE / "run"
    shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir(parents=True)
    fixture_file = run_dir / "fixtures.json"
    fixture_file.write_text(json.dumps(fixtures(), indent=1))

    capture = ROOT / "ops" / "scripts" / "design-capture.mjs"
    capture_ok = True
    for name, folder in (("original", original), ("current", current)):
        url, server = serve(folder)
        try:
            log(f"Capturing the {name} build ...")
            result = subprocess.run(
                [
                    "node",
                    str(capture),
                    "--build",
                    name,
                    "--url",
                    url,
                    "--fixtures",
                    str(fixture_file),
                    "--out",
                    str(run_dir / name),
                    "--only",
                    ",".join(screens),
                ],
                capture_output=True,
                text=True,
            )
            sys.stdout.write(result.stdout + result.stderr)
            capture_ok = capture_ok and result.returncode == 0
        finally:
            server.shutdown()

    reasons = json.loads((BASELINE / "accepted.json").read_text()) if (BASELINE / "accepted.json").exists() else {}
    results = [compare_screen(screen, run_dir, args.accept) for screen in screens]

    log("")
    log(f"{'screen':<14}{'changed px':>12}{'of screen':>11}{'new px':>9}  result")
    for r in results:
        changed = r.get("changed")
        share = f"{changed / (375 * 812):.2%}" if changed is not None else "-"
        mark = "PASS" if r["ok"] else "FAIL"
        log(
            f"{r['screen']:<14}{changed if changed is not None else '-':>12}{share:>11}{r.get('new', '-'):>9}  "
            f"{mark}{'  ' + r['note'] if r.get('note') else ''}"
        )
        if not r["ok"] and r.get("new"):
            log(f"{'':<14}accepted: {reasons.get(r['screen'], {}).get('why', '(no reason recorded)')}")
            log(f"{'':<14}see .cache/design-check/run/compare/{r['screen']}.png and {r['screen']}.new.png")

    if args.update_screenshots:
        for r in results:
            image = run_dir / "compare" / f"{r['screen']}.png"
            if image.exists():  # 256-colour PNG keeps the repository small
                run(["convert", str(image), "-colors", "256", f"PNG8:{ROOT / 'docs' / 'screenshots' / (r['screen'] + '.png')}"])
        log("Copied the comparison images into docs/screenshots/.")

    ok = capture_ok and all(r["ok"] for r in results)
    log("")
    if args.accept:
        log(
            "Accepted masks written to ops/design-baseline/. Commit them only with the owner's approval "
            "for any new difference, and record the reason in accepted.json and AUDIT.md §5."
        )
    log(
        f"DESIGN CHECK {'PASSED' if ok else 'FAILED'}: {sum(r['ok'] for r in results)}/{len(results)} screens "
        f"have no new difference from the original"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
