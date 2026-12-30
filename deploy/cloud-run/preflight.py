"""Local preflight checks and planning for a Cloud Run release (dry run by default)."""
import argparse
import re
import shutil
import sys

from common import (ROOT, ReleaseError, add_common, git_dirty, load_env_file, print_plan,
                    resolve_target, validate_image_digest)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--nonsecret-env", default="", help="Reviewed nonsecret environment YAML")
    parser.add_argument("--image", default="", help="Reviewed image digest")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        if args.image:
            validate_image_digest(args.image)
        if args.nonsecret_env:
            if not target["raw"]["mode"] or not target["raw"]["expected_origin"]:
                raise ReleaseError("Provide --mode and --expected-origin to validate the environment file.")
            load_env_file(args.nonsecret_env, mode=target["raw"]["mode"],
                          expected_origin=target["raw"]["expected_origin"])
        elif args.apply:
            raise ReleaseError("Apply requires --nonsecret-env for validation.")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        pinned = re.search(r"^FROM python:3\.12-slim-bookworm@sha256:[0-9a-f]{64}$",
                           dockerfile, re.M) is not None
        ignore_exists = (ROOT / ".dockerignore").is_file()
        if not pinned or not ignore_exists:
            raise ReleaseError("Dockerfile base pin or .dockerignore is missing.")
        if args.apply:
            if git_dirty():
                raise ReleaseError("Apply requires a clean Git working tree.")
            for tool in ("docker", "gcloud"):
                if not shutil.which(tool):
                    raise ReleaseError(f"Required local tool is missing: {tool}")
        lines = [
            f"environment={target['environment']}",
            f"target project={target['project']} region={target['region']} "
            f"service={target['service']} mode={target['mode']}",
            f"expected origin={target['expected_origin']} sha={target['sha']}",
            f"git working tree: {'dirty' if git_dirty() else 'clean'}",
            "Dockerfile python base pinned by digest: yes",
            ".dockerignore allowlist present: yes",
            f"nonsecret environment file validated: {'yes' if args.nonsecret_env else 'not provided'}",
            "billing, budget alerts, Artifact Registry retention and SMTP sender are operator gates",
            "planned next: build -> bootstrap -> release -> smoke -> rollback check",
        ]
        if args.apply:
            lines.append("local tools available: docker and gcloud")
        print_plan("preflight", target, lines)
        return 0
    except ReleaseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
