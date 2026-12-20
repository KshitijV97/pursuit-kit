"""Pursuit Kit's local stdio adapter. It only submits client-written drafts."""
import argparse
import json
from contextlib import ExitStack
from http.client import HTTPConnection
from threading import Thread

from mcp.server.fastmcp import FastMCP

from app import LOCAL_MCP_CLIENTS, PORT, ROOT, UserError, new_server
from chat_tools import INSTRUCTIONS, preview, register_tools


def build_server(port, stack, start=False, client="OpenCode"):
    base = f"http://127.0.0.1:{port}"
    mcp = FastMCP("Pursuit Kit", instructions=INSTRUCTIONS)

    def call(path, body):
        # Keep the local request token and profile contact fields outside MCP results.
        conn = HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            try:
                conn.connect()
            except ConnectionRefusedError:
                if not start:
                    raise UserError("Start Pursuit Kit locally and retry.") from None
                server = stack.enter_context(new_server(port, ROOT / ".pursuit-kit"))
                Thread(target=server.serve_forever, daemon=True).start()
                stack.callback(server.shutdown)
                conn.connect()
            conn.request("GET", "/api/state")
            token = json.load(conn.getresponse())["token"]
            conn.request("POST", path, json.dumps(body),
                         {"X-Pursuit-Token": token, "Content-Type": "application/json"})
            response = conn.getresponse()
            result = json.load(response)
            if response.status != 200:
                raise UserError(result.get("error", "Could not complete the request."))
            return result
        except (OSError, KeyError, json.JSONDecodeError):
            raise UserError(f"Check the local Pursuit Kit server at {base}.") from None
        finally:
            conn.close()

    def submit(owner, job, label, bullets, route):
        run = call("/api/generate", {"job": job, "role": "Use job description", "label": label,
                                     "agentDraft": {"bullets": bullets}, "client": route["client"]})
        return preview(run, base + "/#history")

    def workspace_url(owner):
        call("/api/career", {"action": "review"})
        return base

    register_tools(mcp, lambda: (None, client), lambda owner, body: call("/api/career", body),
                   lambda owner, job: call("/api/harness/context", {"job": job}), submit, workspace_url)
    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--start", action="store_true", help="Start the local app on first use if needed.")
    parser.add_argument("--client", choices=LOCAL_MCP_CLIENTS, default="OpenCode",
                        help="Display label for the calling client, independent of model selection.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    with ExitStack() as stack:
        build_server(args.port, stack, args.start, args.client).run(transport="stdio")
