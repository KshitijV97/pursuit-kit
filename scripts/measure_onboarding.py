"""Record one sanitized onboarding timing sample. Never schedules or retries probes.

Local origins are allowed by default. A remote origin must be HTTPS and listed
exactly with --allow-remote. The output keeps timing marks, counts and fixed
response classes only: no URLs with queries, headers, payloads or screenshots.
"""
import argparse
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCHEMA = "pursuit-onboarding-measure/1"
DEFAULT_ORIGIN = "http://127.0.0.1:8000"
SCENARIOS = ("guide", "readyz", "discovery", "mcp-challenge", "oauth")
START_CLASSES = ("cold-instance", "idle-first-request", "warm", "paused-database", "unknown")
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
GUIDE_MARKER = "Connect your AI client"
MCP_PROBE = b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
MARKS = {
    "first-usable-ui": "first_usable_ui_ms",
    "discovery": "discovery_ms",
    "unauthenticated-mcp-challenge": "unauthenticated_mcp_challenge_ms",
    "consent": "consent_ms",
    "first-open-workspace": "first_open_workspace_ms",
}


def validate_origin(value, allowed_remote=()):
    """Return a normalized origin or reject credentials, paths and unlisted hosts."""
    if not value or value != value.strip() or value.endswith("/"):
        raise ValueError("Use an origin without a trailing slash.")
    parts = urlsplit(value)
    if parts.username or parts.password or parts.query or parts.fragment or parts.path:
        raise ValueError("Origin cannot include credentials, a path, query or fragment.")
    if not parts.hostname:
        raise ValueError("Include a host in the origin.")
    if parts.scheme not in ("http", "https"):
        raise ValueError("Use HTTP on loopback or HTTPS for a remote test origin.")
    allowed = {validate_remote_origin(item) for item in allowed_remote}
    normalized = f"{parts.scheme}://{parts.netloc}"
    if parts.scheme == "http" and parts.hostname not in LOOPBACK:
        raise ValueError("Remote origins require HTTPS.")
    if parts.hostname in LOOPBACK:
        if parts.port is not None and not 1 <= parts.port <= 65535:
            raise ValueError("Use a valid loopback port.")
        return normalized
    if normalized not in allowed:
        raise ValueError("List this remote test origin exactly with --allow-remote.")
    if parts.port not in (None, 443):
        raise ValueError("Remote test origins cannot use a custom port.")
    return normalized


def validate_remote_origin(value):
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.path or parts.query or parts.fragment or parts.port not in (None, 443)):
        raise ValueError("--allow-remote needs an HTTPS origin without a path, port, query or fragment.")
    return f"https://{parts.netloc}"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(origin, path, *, method="GET", body=None, headers=None, timeout=30.0):
    """Make one request without following redirects. Returns status, headers, body and seconds."""
    request = Request(origin + path, data=body, method=method, headers=headers or {})
    opener = build_opener(NoRedirect)
    started = time.monotonic()
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(1_000_000)
            return response.status, response.headers, data, time.monotonic() - started
    except HTTPError as exc:
        data = exc.read(1_000_000) if exc.fp else b""
        return exc.code, exc.headers, data, time.monotonic() - started
    except TimeoutError:
        return None, None, b"", time.monotonic() - started
    except URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError):
            return None, None, b"", time.monotonic() - started
        return "network_error", None, b"", time.monotonic() - started


def json_body(data):
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def elapsed_ms(seconds):
    return round(max(0.0, seconds) * 1000, 1)


def blank_record(args, origin):
    return {
        "schema": SCHEMA,
        "scenario": args.scenario,
        "origin": origin,
        "release_id": args.release or "unknown",
        "region": args.region or "unspecified",
        "start_classification": args.start_classification,
        "response_class": "invalid",
        "elapsed_ms": None,
        "first_usable_ui_ms": None,
        "discovery_ms": None,
        "unauthenticated_mcp_challenge_ms": None,
        "consent_ms": None,
        "first_open_workspace_ms": None,
        "http_redirects": 0,
        "deliberate_user_actions": 0,
        "logical_attempts": 1,
    }


def classify_status(status):
    return "redirect" if status in REDIRECT_STATUSES else None


def transport_failure(status):
    if status is None:
        return "timeout"
    if status == "network_error":
        return "network_error"
    return None


def measure(args, origin):
    record = blank_record(args, origin)
    if args.scenario == "oauth":
        marks = {}
        for item in args.mark or []:
            name, separator, value = item.partition("=")
            if not separator or name not in MARKS:
                raise ValueError("Use --mark NAME=MILLISECONDS with a known timing mark.")
            try:
                millis = float(value)
            except ValueError:
                raise ValueError("Timing marks must be numbers in milliseconds.") from None
            if not 0 <= millis < 86_400_000:
                raise ValueError("Timing marks must be non-negative milliseconds.")
            marks[MARKS[name]] = round(millis, 1)
        if not marks:
            raise ValueError("The oauth scenario records human-timed marks; pass at least one --mark.")
        if args.redirects < 0 or args.user_actions < 0:
            raise ValueError("Counts cannot be negative.")
        record.update(marks)
        record["response_class"] = "manual"
        record["elapsed_ms"] = max(marks.values())
        record["http_redirects"] = args.redirects
        record["deliberate_user_actions"] = args.user_actions
        return record

    if args.scenario == "guide":
        status, headers, body, seconds = fetch(
            origin, "/", timeout=args.timeout,
            headers={"Accept": "text/html", "Cache-Control": "no-cache"})
        record["elapsed_ms"] = elapsed_ms(seconds)
        redirect = classify_status(status)
        failure = transport_failure(status)
        if redirect:
            record["response_class"] = redirect
            record["http_redirects"] = 1
        elif failure:
            record["response_class"] = failure
        elif status != 200:
            record["response_class"] = "unexpected_status"
        else:
            try:
                text = body.decode("utf-8")
            except UnicodeDecodeError:
                text = ""
            if GUIDE_MARKER in text:
                record["response_class"] = "ok"
                record["first_usable_ui_ms"] = elapsed_ms(seconds)
            else:
                record["response_class"] = "invalid"
        return record

    if args.scenario == "readyz":
        status, headers, body, seconds = fetch(origin, "/readyz", timeout=args.timeout)
        record["elapsed_ms"] = elapsed_ms(seconds)
        redirect = classify_status(status)
        if redirect:
            record["response_class"] = redirect
            record["http_redirects"] = 1
            return record
        if transport_failure(status):
            record["response_class"] = transport_failure(status)
            return record
        payload = json_body(body)
        content_type = (headers.get("Content-Type", "") if headers else "").split(";")[0].strip().lower()
        if status == 200 and content_type == "application/json" and payload == {"status": "ready"}:
            record["response_class"] = "ready"
        elif status == 503 and content_type == "application/json" and payload == {"status": "unavailable"}:
            record["response_class"] = "unavailable"
        elif content_type == "application/json":
            record["response_class"] = "invalid"
        else:
            record["response_class"] = "invalid"
        return record

    if args.scenario == "discovery":
        status, headers, body, seconds = fetch(
            origin, "/.well-known/oauth-authorization-server", timeout=args.timeout,
            headers={"Accept": "application/json"})
        record["elapsed_ms"] = elapsed_ms(seconds)
        redirect = classify_status(status)
        if redirect:
            record["response_class"] = redirect
            record["http_redirects"] = 1
            return record
        if transport_failure(status):
            record["response_class"] = transport_failure(status)
            return record
        payload = json_body(body)
        if status == 200 and payload and payload.get("issuer") == origin:
            record["response_class"] = "ok"
            record["discovery_ms"] = elapsed_ms(seconds)
        elif status == 200 and payload:
            record["response_class"] = "invalid"
        else:
            record["response_class"] = "unexpected_status"
        return record

    if args.scenario == "mcp-challenge":
        status, headers, body, seconds = fetch(
            origin, "/mcp", method="POST", body=MCP_PROBE, timeout=args.timeout,
            headers={"Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream",
                     "MCP-Protocol-Version": "2025-11-25"})
        record["elapsed_ms"] = elapsed_ms(seconds)
        redirect = classify_status(status)
        if redirect:
            record["response_class"] = redirect
            record["http_redirects"] = 1
            return record
        if transport_failure(status):
            record["response_class"] = transport_failure(status)
            return record
        challenge = headers.get("WWW-Authenticate", "") if headers else ""
        if status == 401 and ("Bearer" in challenge or "resource_metadata" in challenge):
            record["response_class"] = "challenge"
            record["unauthenticated_mcp_challenge_ms"] = elapsed_ms(seconds)
        elif status == 401:
            record["response_class"] = "invalid"
        else:
            record["response_class"] = "unexpected_status"
        return record

    raise ValueError("Unknown scenario.")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=DEFAULT_ORIGIN, help="Local origin by default")
    parser.add_argument("--scenario", choices=SCENARIOS, required=True)
    parser.add_argument("--output", type=Path, required=True, help="JSON file for the single sample")
    parser.add_argument("--allow-remote", action="append", default=[], metavar="ORIGIN",
                        help="Explicitly allow one remote HTTPS test origin")
    parser.add_argument("--release", default="", help="Release ID or Git commit label")
    parser.add_argument("--region", default="", help="Client or deployment region label")
    parser.add_argument("--start-classification", choices=START_CLASSES, default="unknown")
    parser.add_argument("--timeout", type=float, default=30.0, help="Single request timeout in seconds")
    parser.add_argument("--mark", action="append", default=[], metavar="NAME=MS",
                        help="Human-timed mark for --scenario oauth")
    parser.add_argument("--redirects", type=int, default=0, help="Observed redirects for --scenario oauth")
    parser.add_argument("--user-actions", type=int, default=0, help="Deliberate user actions for --scenario oauth")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not 0.05 <= args.timeout <= 300:
        raise SystemExit("Use a timeout between 0.05 and 300 seconds.")
    try:
        origin = validate_origin(args.origin, args.allow_remote)
        record = measure(args, origin)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
