"""Plan or run the one-time schema bootstrap job (dry run by default)."""
import argparse
import shlex
import subprocess
import sys

from common import (ReleaseError, ROLE, SERVICE, add_common, print_plan, require, resolve_target,
                    run_checked, validate_account, validate_image_digest, validate_secret_ref)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--image", default="", help="Reviewed image digest containing hosted.bootstrap")
    parser.add_argument("--bootstrap-account", default="", help="Dedicated bootstrap service account")
    parser.add_argument("--runtime-role", default="", help="Least-privilege app database role")
    parser.add_argument("--db-secret", default="", help="Pinned ref for the provisioner DATABASE_URL, never the runtime one")
    parser.add_argument("--job-name", default="", help="Isolated Cloud Run job name")
    parser.add_argument("--verify-only", action="store_true", help="Check the schema without changing it")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        image = validate_image_digest(args.image) if args.image else "<image-by-digest>"
        account = validate_account(args.bootstrap_account, "--bootstrap-account") \
            if args.bootstrap_account else "<bootstrap-service-account>"
        role = require(args.runtime_role, "runtime role", ROLE,
                       "Set --runtime-role to a lowercase database role name.") \
            if args.runtime_role else "<runtime-role>"
        db_secret = validate_secret_ref(args.db_secret, "--db-secret") \
            if args.db_secret else "<db-secret-ref>"
        if args.job_name:
            job = require(args.job_name, "job name", SERVICE,
                          "Set --job-name to a bounded Cloud Run job name.")
        elif target["raw"]["service"]:
            job = require(f"{target['raw']['service']}-bootstrap", "job name", SERVICE,
                          "The derived bootstrap job name is too long; set --job-name.")
        else:
            job = "<service>-bootstrap"
        if args.apply:
            missing = [
                label for label, value in (
                    ("--image", args.image), ("--bootstrap-account", args.bootstrap_account),
                    ("--runtime-role", args.runtime_role), ("--db-secret", args.db_secret),
                ) if not value
            ]
            if missing:
                raise ReleaseError("Apply requires " + ", ".join(missing) + ".")
        project, region = target["project"], target["region"]
        args_value = f"-m,hosted.bootstrap,--runtime-role,{role}"
        if args.verify_only:
            args_value += ",--verify-only"
        deploy = [
            "gcloud", "run", "jobs", "deploy", job,
            "--project", project, "--region", region, "--image", image,
            "--service-account", account, "--set-secrets", f"DATABASE_URL={db_secret}",
            "--command", "python", f"--args={args_value}",
            "--max-retries", "0", "--task-timeout", "600s",
        ]
        execute = [
            "gcloud", "run", "jobs", "execute", job,
            "--project", project, "--region", region, "--wait",
        ]
        lines = [
            "bootstrap runs once in an isolated job, never during container startup",
            f"job={job} image={image} bootstrap_account={account} runtime_role={role}",
            f"secret reference DATABASE_URL={db_secret} (provisioner login; no secret value in arguments)",
            "command: " + shlex.join(deploy),
            "command: " + shlex.join(execute),
            "verify tables, runtime grants, TLS hostname and absence of pursuit_private from the Data API",
        ]
        print_plan("bootstrap", target, lines)
        if args.apply:
            run_checked(deploy, apply=True)
            run_checked(execute, apply=True)
        return 0
    except (ReleaseError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
