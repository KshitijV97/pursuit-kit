"""Smoke-test a built Pursuit Kit image with synthetic configuration.

Starts the image read-only on a changed port, checks health, readiness, pages,
discovery, MCP challenge and plugin archives, exercises PDF/DOCX generation
inside the image, verifies SIGTERM shutdown and checks missing configuration
and TLS material fail closed without printing secret values.
"""
import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile
from io import BytesIO


EXPORT_SCRIPT = r"""
import json, resource, time
from app import resume_word
from hosted.layout import render_pdf
started = time.monotonic()
run = {
    "contact": {"name": "Alex Smoke", "contact": "alex@example.test",
                "linkedin": "https://www.linkedin.com/in/example", "portfolio": "",
                "github": "https://github.com/example"},
    "bullets": [{"section": "Experience", "source": {"heading": "Engineer at Example"},
                 "text": "Built a Python scheduler for 3 services."}],
}
pdf = render_pdf(run)
docx = resume_word(run)
print(json.dumps({
    "pdf_bytes": len(pdf),
    "pdf_magic": pdf[:8].decode("ascii", "replace"),
    "pdf_vera": b"Vera" in pdf,
    "docx_bytes": len(docx),
    "docx_zip": docx[:2] == b"PK",
    "maxrss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
}))
"""

TLS_SCRIPT = r"""
import ssl
from hosted.store import postgres_tls
config = postgres_tls("postgresql://user@example-project.pooler.supabase.com:5432/postgres")
assert config["sslmode"] == "verify-full", config
try:
    ssl.create_default_context(cafile=config["sslrootcert"])
except Exception:
    print("missing_tls_material_failed_closed")
else:
    raise SystemExit("Missing TLS material was accepted")
"""


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def get(url, *, method="GET", body=None, headers=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(url, data=data, method=method, headers=headers or {})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, {key.lower(): value for key, value in response.headers.items()}, response.read()
    except HTTPError as exc:
        return exc.code, {key.lower(): value for key, value in exc.headers.items()}, exc.read()


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_ready(base, timeout=45):
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            status, headers, body = get(base + "/readyz", timeout=2)
            last = str(status)
            if status == 200 and json.loads(body) == {"status": "ready"}:
                return
        except Exception as exc:
            last = type(exc).__name__
        time.sleep(0.25)
    raise RuntimeError(f"Container did not become ready ({last})")


def http_checks(base):
    status, headers, body = get(base + "/healthz")
    check(status == 200 and json.loads(body) == {"status": "alive"}, "healthz")
    check(headers.get("cache-control") == "no-store", "healthz cache policy")
    status, headers, body = get(base + "/readyz")
    check(status == 200 and json.loads(body) == {"status": "ready"}, "readyz")
    check(headers.get("cache-control") == "no-store", "readyz cache policy")

    status, headers, body = get(base + "/sign-in")
    check(status == 200 and b"Continue with Google" in body, "sign-in page")
    status, headers, body = get(base + "/style.css")
    check(status == 200 and b"--" in body and "text/css" in headers.get("content-type", ""), "style.css")

    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
        status, headers, body = get(base + path)
        check(status == 200 and json.loads(body)["resource"] == base + "/mcp", path)
    status, headers, body = get(base + "/.well-known/oauth-authorization-server")
    metadata = json.loads(body)
    check(status == 200 and metadata["issuer"].rstrip("/") == base, "authorization-server discovery")

    challenge_body = b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
    status, headers, body = get(base + "/mcp", method="POST", body=json.loads(challenge_body), headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25"})
    check(status == 401, "valid unauthorized MCP challenge status")
    check("Bearer" in headers.get("www-authenticate", "") or
          "resource_metadata" in headers.get("www-authenticate", ""), "MCP challenge header")

    for client in ("codex", "claude-code", "antigravity"):
        status, headers, body = get(base + f"/plugins/{client}.zip")
        check(status == 200 and body[:2] == b"PK", f"plugin archive {client}")
        with ZipFile(BytesIO(body)) as archive:
            text = "".join(archive.read(name).decode() for name in archive.namelist())
            check(base + "/mcp" in text, f"plugin archive URL {client}")


def run_checks(args):
    port = args.port or free_port()
    base = f"http://127.0.0.1:{port}"
    cookie_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    name = f"pursuit-smoke-{os.getpid()}"
    environment = {
        "PORT": str(port), "PUBLIC_URL": base, "DATABASE_URL": "sqlite:////tmp/smoke.db",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "synthetic-smoke-key-not-for-production",
        "HOSTED_COOKIE_KEY": cookie_key, "PURSUIT_PUBLIC_GOOGLE": "true",
        "SCHEMA_MODE": "auto",
    }
    command = ["docker", "run", "-d", "--name", name, "--platform", args.platform,
               "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
               "-p", f"127.0.0.1:{port}:{port}"]
    for key, value in environment.items():
        command += ["-e", f"{key}={value}"]
    command.append(args.image)
    try:
        started = subprocess.run(command, capture_output=True, text=True, timeout=60)
        check(started.returncode == 0, "docker run failed: " + started.stderr.strip()[:400])
        wait_ready(base)
        http_checks(base)

        export = subprocess.run(
            ["docker", "exec", "-i", name, "python", "-"], input=EXPORT_SCRIPT,
            capture_output=True, text=True, timeout=60)
        check(export.returncode == 0, "in-image export smoke failed: " + export.stderr.strip()[:400])
        result = json.loads(export.stdout.strip().splitlines()[-1])
        check(result["pdf_magic"] == "%PDF-1.4" and result["pdf_vera"], "ReportLab Vera PDF")
        check(result["docx_zip"] and result["docx_bytes"] > 1000, "DOCX generation")
        print("PDF/DOCX:", json.dumps(result, sort_keys=True))

        stats = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", name],
            capture_output=True, text=True, timeout=30)
        if stats.returncode == 0:
            print("Container RSS:", stats.stdout.strip())

        stop = subprocess.run(["docker", "stop", "--signal", "TERM", "--time", "10", name],
                              capture_output=True, text=True, timeout=30)
        check(stop.returncode == 0, "SIGTERM stop failed")
        info = subprocess.run(["docker", "inspect", "--format", "{{.State.ExitCode}}", name],
                              capture_output=True, text=True, timeout=30)
        check(info.returncode == 0 and info.stdout.strip() == "0",
              f"SIGTERM should exit cleanly, got {info.stdout.strip()}")
        print("Sign-in, CSS, discovery, MCP challenge, plugins, exports and SIGTERM: PASS")
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=30)


def fail_closed_checks(args):
    missing = ["docker", "run", "--rm", "--platform", args.platform, "--read-only",
               "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
               "-e", "PUBLIC_URL=http://127.0.0.1:9999",
               "-e", "SUPABASE_URL=https://example.supabase.co",
               "-e", "SUPABASE_PUBLISHABLE_KEY=canary-secret-must-not-appear",
               "-e", "HOSTED_COOKIE_KEY=Y2FuYXJ5LWNvb2tpZS1rZXktbXVzdC1ub3QtYXBwZWFy",
               args.image]
    result = subprocess.run(missing, capture_output=True, text=True, timeout=60)
    check(result.returncode != 0, "missing configuration should fail startup")
    combined = result.stdout + result.stderr
    check("canary-secret" not in combined and "Y2FuYXJ5" not in combined,
          "missing configuration leaked a secret value")
    check("DATABASE_URL" in combined, "missing configuration should name the missing setting")
    print("Missing configuration fails closed without leaking secrets: PASS")

    with tempfile.NamedTemporaryFile() as empty:
        result = subprocess.run(
            ["docker", "run", "--rm", "--platform", args.platform, "--read-only",
             "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
             "--mount", f"type=bind,source={empty.name},target=/app/hosted/prod-ca-2021.crt,readonly",
             "--entrypoint", "python", args.image, "-c", TLS_SCRIPT],
            capture_output=True, text=True, timeout=60)
    check(result.returncode == 0 and "missing_tls_material_failed_closed" in result.stdout,
          "missing TLS material was not rejected: " + result.stderr.strip()[:300])
    print("Missing TLS material fails closed: PASS")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Local image tag or digest reference")
    parser.add_argument("--platform", default="linux/amd64")
    parser.add_argument("--port", type=int, default=0, help="Container port; default picks a free port")
    parser.add_argument("--skip-fail-closed", action="store_true")
    args = parser.parse_args(argv)
    if args.port and not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged port between 1024 and 65535.")
    run_checks(args)
    if not args.skip_fail_closed:
        fail_closed_checks(args)
    print("Container smoke checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
