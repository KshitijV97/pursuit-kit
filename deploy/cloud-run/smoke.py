"""External release smoke checks (dry run by default; no network in dry run)."""
import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from common import (ReleaseError, add_common, print_plan, resolve_target, validate_origin)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, *, method="GET", body=None, headers=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(url, data=data, method=method, headers=headers or {})
    opener = build_opener(NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except HTTPError as exc:
        return exc.code, exc.headers, exc.read()
    except (URLError, TimeoutError):
        return None, None, b""


def check(condition, message):
    if not condition:
        raise ReleaseError(message)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    add_common(parser)
    parser.add_argument("--guide-origin", default="", help="Expected Pages origin for readiness CORS")
    parser.add_argument("--bearer-token-env", default="",
                        help="Environment variable name holding a synthetic valid MCP bearer token")
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        target = resolve_target(args)
        if args.guide_origin:
            validate_origin(args.guide_origin, "--guide-origin")
        origin = target["raw"]["expected_origin"]
        if args.apply and not origin:
            raise ReleaseError("Apply requires --expected-origin.")
        lines = [
            f"origin={origin or '<expected-origin>'}",
            "GET /healthz expects 200 JSON status alive and no-store",
            "GET /readyz expects 200 JSON status ready and no-store",
            "GET /.well-known/oauth-authorization-server expects issuer equal to origin",
            "GET /.well-known/oauth-protected-resource and /mcp expect resource origin/mcp",
            "POST /mcp without token and with a bad token expect application 401 challenge",
        ]
        if args.guide_origin:
            lines.append(f"GET /readyz with Origin {args.guide_origin} expects exact CORS permission")
            lines.append("GET /readyz with an unlisted Origin expects no CORS permission")
        if args.bearer_token_env:
            lines.append(f"POST /mcp with a synthetic token from {args.bearer_token_env} expects 200")
        print_plan("smoke", target, lines)
        if not args.apply:
            return 0
        if args.bearer_token_env and not os.environ.get(args.bearer_token_env):
            raise ReleaseError("The bearer token environment variable is not set.")
        token = os.environ.get(args.bearer_token_env, "") if args.bearer_token_env else ""

        status, headers, body = request(origin + "/healthz")
        check(status == 200 and json.loads(body) == {"status": "alive"}, "/healthz response")
        check(headers.get("Cache-Control") == "no-store", "/healthz cache policy")
        status, headers, body = request(origin + "/readyz")
        check(status == 200 and json.loads(body) == {"status": "ready"}, "/readyz response")
        check(headers.get("Cache-Control") == "no-store", "/readyz cache policy")
        status, headers, body = request(origin + "/.well-known/oauth-authorization-server")
        metadata = json.loads(body)
        check(status == 200 and metadata["issuer"].rstrip("/") == origin, "issuer discovery")
        for field in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
            check(metadata.get(field, "").startswith(origin + "/"), f"discovery {field}")
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            status, headers, body = request(origin + path)
            payload = json.loads(body)
            check(status == 200 and payload["resource"] == origin + "/mcp", path)
            check([item.rstrip("/") for item in payload["authorization_servers"]] == [origin],
                  f"{path} authorization server")
        probe = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        mcp_headers = {"Content-Type": "application/json",
                       "Accept": "application/json, text/event-stream",
                       "MCP-Protocol-Version": "2025-11-25"}
        status, headers, body = request(origin + "/mcp", method="POST", body=probe, headers=mcp_headers)
        check(status == 401 and "Bearer" in headers.get("WWW-Authenticate", ""), "MCP unauth challenge")
        status, headers, body = request(origin + "/mcp", method="POST", body=probe,
                                        headers={**mcp_headers, "Authorization": "Bearer invalid-smoke-token"})
        check(status == 401 and "Bearer" in headers.get("WWW-Authenticate", ""), "MCP bad-token challenge")
        if args.guide_origin:
            status, headers, body = request(origin + "/readyz", headers={"Origin": args.guide_origin})
            check(status == 200 and headers.get("Access-Control-Allow-Origin") == args.guide_origin,
                  "guide CORS permission")
            check("Origin" in headers.get("Vary", ""), "guide CORS Vary")
            status, headers, body = request(origin + "/readyz",
                                            headers={"Origin": "https://unlisted.example.test"})
            check("Access-Control-Allow-Origin" not in headers, "unlisted CORS permission")
        if token:
            status, headers, body = request(origin + "/mcp", method="POST", body=probe,
                                            headers={**mcp_headers, "Authorization": "Bearer " + token})
            check(status == 200 and b'"result"' in body, "valid bearer reaches MCP")
        print("Smoke checks passed for " + origin)
        return 0
    except (ReleaseError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
