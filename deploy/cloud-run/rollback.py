"""Plan or run a same-origin Cloud Run traffic rollback (dry run by default)."""
import argparse
import shlex
import subprocess
import sys

from common import (REVISION, ReleaseError, add_common, print_plan, require, resolve_target,
                    run_checked)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--previous-revision", default="",
                        help="Known-good revision for the same service and origin")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        revision = require(args.previous_revision, "previous revision", REVISION,
                           "Set --previous-revision to a known-good Cloud Run revision.") \
            if args.previous_revision else "<previous-revision>"
        if args.apply and not args.previous_revision:
            raise ReleaseError("Apply requires --previous-revision.")
        command = [
            "gcloud", "run", "services", "update-traffic", target["service"],
            "--project", target["project"], "--region", target["region"],
            "--to-revisions", f"{revision}=100",
        ]
        lines = [
            "same-origin rollback only: check the intended service, region and revision first",
            "command: " + shlex.join(command),
            "for a failed hostname move, block the new host, drain, isolate abandoned issuer state, "
            "restore the old Site URL and redirects, and reopen the old host per the M7 runbook",
            "never restore previously revoked tokens or overwrite newer career data with an old backup",
        ]
        print_plan("rollback", target, lines)
        if args.apply:
            run_checked(command, apply=True)
        return 0
    except (ReleaseError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
