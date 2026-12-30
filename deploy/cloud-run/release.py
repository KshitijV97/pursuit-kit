"""Plan or run a Cloud Run release with pinned secrets and a reviewed digest."""
import argparse
import shlex
import subprocess
import sys

from common import (ReleaseError, SERVICE, add_common, load_env_file, print_plan, require,
                    resolve_target, run_checked, validate_account, validate_image_digest,
                    validate_secret_ref)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--image", default="", help="Reviewed image digest, never a tag")
    parser.add_argument("--nonsecret-env", default="", help="Reviewed nonsecret environment YAML")
    parser.add_argument("--runtime-account", default="", help="Runtime service account")
    parser.add_argument("--db-secret", default="", help="Pinned DATABASE_URL secret ref")
    parser.add_argument("--supabase-secret", default="", help="Pinned SUPABASE_PUBLISHABLE_KEY secret ref")
    parser.add_argument("--cookie-secret", default="", help="Pinned HOSTED_COOKIE_KEY secret ref")
    parser.add_argument("--phase", choices=("initial", "update"), default="initial",
                        help="Initial private rollout or later no-traffic revision promotion")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        image = validate_image_digest(args.image) if args.image else "<image-by-digest>"
        account = validate_account(args.runtime_account, "--runtime-account") \
            if args.runtime_account else "<runtime-service-account>"
        db_secret = validate_secret_ref(args.db_secret, "--db-secret") \
            if args.db_secret else "<db-secret-ref>"
        supabase_secret = validate_secret_ref(args.supabase_secret, "--supabase-secret") \
            if args.supabase_secret else "<supabase-secret-ref>"
        cookie_secret = validate_secret_ref(args.cookie_secret, "--cookie-secret") \
            if args.cookie_secret else "<cookie-secret-ref>"
        if args.nonsecret_env:
            if not target["raw"]["mode"] or not target["raw"]["expected_origin"]:
                raise ReleaseError("Provide --mode and --expected-origin to validate the environment file.")
            load_env_file(args.nonsecret_env, mode=target["raw"]["mode"],
                          expected_origin=target["raw"]["expected_origin"])
        elif args.apply:
            raise ReleaseError("Apply requires --nonsecret-env.")
        if args.apply:
            missing = [
                label for label, value in (
                    ("--image", args.image), ("--runtime-account", args.runtime_account),
                    ("--db-secret", args.db_secret), ("--supabase-secret", args.supabase_secret),
                    ("--cookie-secret", args.cookie_secret), ("--nonsecret-env", args.nonsecret_env),
                ) if not value
            ]
            if missing:
                raise ReleaseError("Apply requires " + ", ".join(missing) + ".")
        project, region, service = target["project"], target["region"], target["service"]
        env_path = args.nonsecret_env or "<reviewed-nonsecret-env.yaml>"
        deploy = [
            "gcloud", "run", "deploy", service,
            "--project", project, "--region", region, "--image", image,
            "--service-account", account, "--port", "8080",
            "--cpu", "1", "--memory", "512Mi", "--concurrency", "4", "--timeout", "120s",
            "--min", "0", "--max", "2", "--cpu-throttling",
            "--env-vars-file", env_path,
            "--set-secrets",
            f"DATABASE_URL={db_secret},SUPABASE_PUBLISHABLE_KEY={supabase_secret},"
            f"HOSTED_COOKIE_KEY={cookie_secret}",
        ]
        lines = [
            f"environment={target['environment']} phase={args.phase}",
            f"target project={project} region={region} service={service} mode={target['mode']}",
            f"image digest={image} runtime account={account}",
            f"secret references: DATABASE_URL={db_secret}, "
            f"SUPABASE_PUBLISHABLE_KEY={supabase_secret}, HOSTED_COOKIE_KEY={cookie_secret}",
            f"nonsecret environment file={env_path}",
            "resources: 1 vCPU, 512 MiB, concurrency 4, timeout 120s, min 0, max 2, cpu throttling",
        ]
        if args.phase == "initial":
            deploy.append("--no-allow-unauthenticated")
            lines.append("command: " + shlex.join(deploy))
            lines.append("initial service stays private; verify authenticated smoke, then grant public "
                         "invocation only with operator approval")
        else:
            deploy.append("--no-traffic")
            promote = [
                "gcloud", "run", "services", "update-traffic", service,
                "--project", project, "--region", region, "--to-revisions", "<new-revision>=100",
            ]
            lines.append("command: " + shlex.join(deploy))
            lines.append("then promote the exact new revision: " + shlex.join(promote))
            lines.append("do not reapply an initial private IAM policy to an already-public service")
        print_plan("release", target, lines)
        if args.apply:
            run_checked(deploy, apply=True)
            if args.phase == "update":
                described = subprocess.run([
                    "gcloud", "run", "services", "describe", service,
                    "--project", project, "--region", region,
                    "--format", "value(status.latestCreatedRevisionName)",
                ], capture_output=True, text=True, check=True)
                revision = described.stdout.strip()
                require(revision, "created revision", SERVICE)
                run_checked([
                    "gcloud", "run", "services", "update-traffic", service,
                    "--project", project, "--region", region,
                    "--to-revisions", f"{revision}=100",
                ], apply=True)
        return 0
    except (ReleaseError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
