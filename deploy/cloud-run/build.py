"""Build the linux/amd64 release image from the allowlisted context (dry run by default)."""
import argparse
import re
import shlex
import subprocess
import sys

from common import (ROOT, ReleaseError, add_common, git_dirty, print_plan, resolve_target,
                    run_checked)

TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,160}:[A-Za-z0-9._-]{1,64}")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--tag", default="", help="Local image tag; release promotes the digest")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        if not re.search(r"^FROM python:3\.12-slim-bookworm@sha256:[0-9a-f]{64}$",
                         dockerfile, re.M):
            raise ReleaseError("Dockerfile must pin python:3.12-slim-bookworm by digest.")
        if args.apply:
            if git_dirty():
                raise ReleaseError("Apply requires a clean Git working tree.")
            if not target["raw"]["sha"]:
                raise ReleaseError("Apply requires --sha.")
        tag = args.tag
        if tag:
            if not TAG.fullmatch(tag) or tag.endswith(":latest"):
                raise ReleaseError("Use a bounded local image tag, never :latest.")
        elif target["raw"]["sha"]:
            tag = f"pursuit-kit:{target['raw']['sha'][:12]}"
        else:
            tag = "pursuit-kit:<sha>"
        build = ["docker", "build", "--platform", "linux/amd64", "-t", tag, "."]
        inspect = ["docker", "image", "inspect", "--format", "{{.Id}}", tag]
        lines = [
            f"image tag={tag} platform=linux/amd64",
            "context: Dockerfile explicit allowlist and .dockerignore",
            "command: " + shlex.join(build),
            "record image digest for review; never promote an unreviewed tag",
        ]
        if args.apply:
            lines.append("after build: inspect image digest and push the reviewed digest to Artifact Registry")
        print_plan("build", target, lines)
        if args.apply:
            run_checked(build, apply=True)
            result = subprocess.run(inspect, capture_output=True, text=True, check=True)
            print(f"Built image digest: {result.stdout.strip()}")
        return 0
    except (ReleaseError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
