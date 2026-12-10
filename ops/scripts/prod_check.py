#!/usr/bin/env python3
"""Check production: health, the e2e journeys, and new Sentry issues for the release.

    python3 ops/scripts/prod_check.py                  # all three, against production
    python3 ops/scripts/prod_check.py --no-journeys    # health and Sentry only
    python3 ops/scripts/prod_check.py --release <sha>  # Sentry for a given release

The release defaults to the commit that the production domain serves (Vercel API,
needs $VERCEL). Sentry needs $SENTRY_TOKEN. The journeys need `npm ci` in frontend/ and
delete every account they create. Exit code 0 only if every check that ran passed.
"""

from __future__ import annotations

import argparse
import sys

from bhubezi_ops import (
    PRODUCTION_URL,
    Check,
    OpsError,
    check_health,
    check_sentry,
    deployment_sha,
    log,
    print_checks,
    production_deployment,
    run_journeys,
)


def prod_check(url: str = PRODUCTION_URL, release: str | None = None, journeys: bool = True, sentry: bool = True) -> list[Check]:
    checks = [check_health(url)]

    if journeys:
        checks.append(run_journeys(url))
    else:
        checks.append(Check("journeys", None, "not run (not asked for)"))

    if sentry:
        try:
            if not release:
                deployment = production_deployment()
                release = deployment_sha(deployment)
                log(f"Production serves {release[:7]} ({deployment.get('id')}, {deployment.get('readyState')})")
            checks.append(check_sentry(release))
        except OpsError as error:
            checks.append(Check("sentry", False, str(error)))
    else:
        checks.append(Check("sentry", None, "not run (not asked for)"))
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=PRODUCTION_URL, help="deployment to check (default: production)")
    parser.add_argument("--release", help="Sentry release (commit SHA); default: what production serves")
    parser.add_argument("--no-journeys", action="store_true", help="skip the e2e journeys")
    parser.add_argument("--no-sentry", action="store_true", help="skip the Sentry check")
    args = parser.parse_args()

    checks = prod_check(args.url, args.release, journeys=not args.no_journeys, sentry=not args.no_sentry)
    ok = all(c.ok is not False for c in checks)
    log("")
    log(f"PROD CHECK {'PASSED' if ok else 'FAILED'}")
    print_checks(checks)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
