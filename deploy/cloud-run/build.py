"""Build the linux/amd64 release image, or push an already smoke-tested one (dry run by default).

Run once to build, check the image with scripts/smoke_container.py, then run
again with --push to publish it. Only the pushed registry digest can be deployed.
"""
import argparse
import re
import shlex
import subprocess
import sys

from common import (ROOT, ReleaseError, add_common, git_dirty, print_plan, resolve_target,
                    run_checked, validate_image_digest, validate_repository)

TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,160}:[A-Za-z0-9._-]{1,64}")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--tag", default="", help="Local image tag; release promotes the digest")
    parser.add_argument("--push", default="", metavar="REPOSITORY",
                        help="Push the built tag to this Artifact Registry image path instead of building")
    return parser


def push(target, tag, repository):
    remote = f"{repository}:{target['raw']['sha'][:12] if target['raw']['sha'] else '<sha>'}"
    commands = [["docker", "tag", tag, remote], ["docker", "push", remote]]
    lines = ["pushes an existing local image; run scripts/smoke_container.py on it first"]
    lines += ["command: " + shlex.join(command) for command in commands]
    lines.append("then record the registry digest and pass it to bootstrap.py and release.py as --image")
    print_plan("push", target, lines)
    if not target["apply"]:
        return
    for command in commands:
        run_checked(command, apply=True)
    result = subprocess.run(["docker", "image", "inspect", "--format",
                             "{{range .RepoDigests}}{{println .}}{{end}}", remote],
                            capture_output=True, text=True, check=True)
    digests = [line for line in result.stdout.split() if line.startswith(repository + "@")]
    if len(digests) != 1:
        raise ReleaseError("Could not read one registry digest for the pushed image.")
    print(f"Release image: {validate_image_digest(digests[0])}")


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
        if args.push:
            if args.apply or (target["raw"]["project"] and target["raw"]["region"]):
                validate_repository(args.push, project=target["raw"]["project"],
                                    region=target["raw"]["region"])
            push(target, tag, args.push)
            return 0
        build = ["docker", "build", "--platform", "linux/amd64", "-t", tag, "."]
        inspect = ["docker", "image", "inspect", "--format", "{{.Id}}", tag]
        lines = [
            f"image tag={tag} platform=linux/amd64",
            "context: Dockerfile explicit allowlist and .dockerignore",
            "command: " + shlex.join(build),
            "next: smoke-test this tag, then rerun with --push to get the registry digest to deploy",
        ]
        print_plan("build", target, lines)
        if args.apply:
            run_checked(build, apply=True)
            result = subprocess.run(inspect, capture_output=True, text=True, check=True)
            print(f"Built local image ID (not deployable): {result.stdout.strip()}")
        return 0
    except (ReleaseError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
