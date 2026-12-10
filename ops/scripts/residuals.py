#!/usr/bin/env python3
"""Report which of Bhubezi's five residual launch risks are still open.

    python3 ops/scripts/residuals.py                 # report; exit 1 if any is open
    python3 ops/scripts/residuals.py --max-open 3    # exit 1 only if more than 3 are open

Each residual is closed only by evidence that a script can check: code that exists,
code that no longer exists, and an owner decision in docs/decisions.md that names the
test enforcing it. Saying "done" in a doc closes nothing.

R1  undecided surfaces: onboarding taxi photos and referral rewards
R2  identity channel: password reset / OTP
R3  media in MongoDB: photos and voice notes stored as bytes in the `images` collection
R4  compliance: in-app account deletion and a POPIA privacy notice
R5  test pollution: journey accounts left in production

Read-only. Standard library only. Works without Claude, from the repository root or anywhere.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DECISIONS = ROOT / "docs" / "decisions.md"


@dataclass
class Residual:
    key: str
    title: str
    problems: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    @property
    def closed(self) -> bool:
        return not self.problems


def read(rel: str) -> str:
    path = ROOT / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def tree_text(rel: str, suffixes: tuple[str, ...]) -> str:
    base = ROOT / rel
    if not base.is_dir():
        return ""
    parts = []
    for path in sorted(base.rglob("*")):
        if path.suffix in suffixes and path.is_file() and "node_modules" not in path.parts and "__pycache__" not in path.parts:
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def parse_decisions() -> dict[str, dict[str, str]]:
    """docs/decisions.md: one `## <key>` section per decision with `Field: value` lines."""
    decisions: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in read("docs/decisions.md").splitlines():
        heading = re.match(r"^##\s+([a-z0-9-]+)\s*$", line)
        if heading:
            current = decisions.setdefault(heading.group(1), {})
            continue
        field_line = re.match(r"^([A-Z][A-Za-z ]+):\s*(.+)$", line)
        if current is not None and field_line:
            current[field_line.group(1).strip().lower()] = field_line.group(2).strip()
    return decisions


def test_exists(ref: str) -> bool:
    """`path::name` must point at a file in the repo that defines or names that test."""
    if "::" not in ref:
        return False
    rel, name = ref.split("::", 1)
    text = read(rel.strip())
    name = name.strip()
    return bool(text) and bool(re.search(rf"(def {re.escape(name)}\b|test\(\s*['\"`]{re.escape(name)})", text))


def require_decision(res: Residual, decisions: dict[str, dict[str, str]], key: str) -> None:
    entry = decisions.get(key)
    if not entry:
        res.problems.append(f"no `## {key}` decision in docs/decisions.md")
        return
    if entry.get("status", "").lower() != "decided":
        res.problems.append(f"decision `{key}` is not `Status: decided` (is {entry.get('status', 'missing')!r})")
        return
    refs = [r.strip() for r in entry.get("enforced by", "").split(",") if r.strip()]
    if not refs:
        res.problems.append(f"decision `{key}` names no `Enforced by:` test")
        return
    missing = [r for r in refs if not test_exists(r)]
    if missing:
        res.problems.append(f"decision `{key}` is enforced by tests that do not exist: {', '.join(missing)}")
        return
    res.evidence.append(f"{key}: {entry.get('decision', '?')} (enforced by {', '.join(refs)})")


def check(decisions: dict[str, dict[str, str]]) -> list[Residual]:
    backend = tree_text("backend/bhubezi_api", (".py",))
    frontend = tree_text("frontend/src", (".ts", ".tsx"))
    e2e = tree_text("frontend/e2e", (".ts",))
    audit = read("AUDIT.md")

    r1 = Residual("R1", "Undecided product surfaces (onboarding taxi photos, referral rewards)")
    require_decision(r1, decisions, "onboarding-taxi-photos")
    require_decision(r1, decisions, "referral-rewards")
    if "This needs an owner decision" in audit or "the reward does not exist yet" in audit:
        r1.problems.append("AUDIT.md §6 still lists taxi photos or referral rewards as undecided")

    r2 = Residual("R2", "Identity channel (password reset / OTP)")
    require_decision(r2, decisions, "identity-channel")
    if not re.search(r"/auth/(password-reset|reset|recover|otp)", backend):
        r2.problems.append("no password-reset/recovery route under /api/auth in backend/bhubezi_api")

    r3 = Residual("R3", "Media stored in MongoDB")
    if re.search(r"\bBinary\(", backend) or re.search(r"\.images\.(update_one|insert_one|replace_one)\(", backend):
        r3.problems.append("backend still writes media bytes to MongoDB (`Binary(` or a write to db.images)")
    else:
        r3.evidence.append("no media bytes written to MongoDB")
    require_decision(r3, decisions, "media-storage")

    r4 = Residual("R4", "Compliance (in-app account deletion, POPIA notice)")
    if not re.search(r"method:\s*['\"]DELETE['\"][\s\S]{0,200}/auth/me|/auth/me['\"`][\s\S]{0,200}method:\s*['\"]DELETE['\"]", frontend):
        r4.problems.append("frontend/src never calls DELETE /api/auth/me (no delete-account button)")
    if not re.search(r"POPIA|Protection of Personal Information", frontend):
        r4.problems.append("frontend/src has no POPIA privacy notice")
    if not re.search(r"[Dd]elete (my )?account", e2e):
        r4.problems.append("no journey deletes an account through the UI")
    require_decision(r4, decisions, "popia-notice")

    r5 = Residual("R5", "Test pollution in production")
    require_decision(r5, decisions, "test-pollution")
    if "older journey runs left accounts" in read("ops/CONTEXT.md"):
        r5.problems.append("ops/CONTEXT.md still records leftover E2E accounts")
    return [r1, r2, r3, r4, r5]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max-open", type=int, default=0, help="exit 1 only if more residuals than this are open")
    args = parser.parse_args()

    residuals = check(parse_decisions())
    for res in residuals:
        print(f"{'CLOSED' if res.closed else 'OPEN  '}  {res.key}  {res.title}")
        for line in res.evidence:
            print(f"          + {line}")
        for line in res.problems:
            print(f"          - {line}")
    still_open = sum(not r.closed for r in residuals)
    print(f"\n{still_open} of {len(residuals)} residuals open (allowed: {args.max_open})")
    return 1 if still_open > args.max_open else 0


if __name__ == "__main__":
    sys.exit(main())
