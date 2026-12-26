"""Local MCP transport for hosted tools plus a separate, private enrollment UI."""
import argparse
import asyncio
import logging
from pathlib import Path
import subprocess
import sys

import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server
from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server

from chat_tools import INSTRUCTIONS, register_resume_tools, register_tools
from desktop.account import Target, SetupError
from desktop.vault import Vault

GUIDANCE = """When the user asks to connect or register, call start_onboarding once.
Never ask for or transmit passwords, authentication links, QR keys or verification codes through chat.
Tell the user to finish the private dialog and call onboarding_status when ready.
Only use the hosted workspace through this harness. Do not fall back to local files."""


def setup_tool(name, description):
    return types.Tool(name=name, description=description, inputSchema={
        "type": "object", "properties": {}, "additionalProperties": False})


class Bridge:
    def __init__(self, target):
        self.target = target
        self.process = None

    def start(self):
        if self.process is None or self.process.poll() is not None:
            t = self.target
            self.process = subprocess.Popen([
                sys.executable, "-m", "desktop.bridge", "--dialog", "--client", t.client,
                "--origin", t.origin, "--auth", t.auth, "--port", str(t.port)],
                cwd=Path(__file__).resolve().parents[1], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"status": "pending", "client": self.target.client,
                "next": "Finish the private Pursuit Kit dialog. Never paste credentials in chat."}

    def access(self):
        with httpx.Client(base_url=self.target.origin, trust_env=False, timeout=90) as http:
            return Vault(self.target).access(http)

    async def forward(self, name, arguments):
        token = await asyncio.to_thread(self.access)
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token},
                                     timeout=90, trust_env=False, follow_redirects=False) as http:
            async with streamable_http_client(self.target.origin + "/mcp", http_client=http,
                                              terminate_on_close=False) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await session.call_tool(name, arguments)

    async def server(self):
        server = Server("Pursuit Kit harness", instructions=GUIDANCE + "\n" + INSTRUCTIONS)
        # Reuse only the tool schemas. Execution always goes to the authenticated host.
        schemas = FastMCP("Pursuit Kit")
        register_tools(schemas, None, None, None, None, None)
        register_resume_tools(schemas, None, None, None, None, None)
        remote = {tool.name: tool for tool in await schemas.list_tools()}

        @server.list_tools()
        async def tools():
            return [
                setup_tool("start_onboarding", "On explicit request open a private desktop dialog for signup, "
                           "confirmation, MFA, profile, recovery, authorization or disconnect. No arguments."),
                setup_tool("onboarding_status", "Check whether this client is connected without retrieving notes."),
                *remote.values(),
            ]

        @server.call_tool()
        async def call(name, arguments):
            try:
                if name == "start_onboarding":
                    return self.start()
                if name == "onboarding_status":
                    if self.process is not None and self.process.poll() is None:
                        return {"status": "pending", "client": self.target.client}
                    result = await self.forward("open_workspace", {})
                    if result.isError:
                        raise SetupError("Access unavailable")
                    return {"status": "connected", "client": self.target.client, "workspace": self.target.origin}
                if name not in remote:
                    raise SetupError("Unknown tool")
                return await self.forward(name, arguments)
            except Exception:
                # Do not relay HTTP exceptions, URLs, keychain errors or process details.
                if name == "onboarding_status":
                    return {"status": "unavailable", "client": self.target.client,
                            "next": "Check connectivity or run start_onboarding to sign in."}
                raise ValueError("Harness unavailable. Check onboarding_status and the private dialog. "
                                 "Check saved changes before retrying a write.") from None
        return server


async def serve(target):
    server = await Bridge(target).server()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main():
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=["Codex", "Claude Code"], required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--auth", required=True)
    parser.add_argument("--port", type=int)
    parser.add_argument("--dialog", action="store_true")
    args = parser.parse_args()
    target = Target(args.origin, args.auth, args.client, args.port or (19877 if args.client == "Codex" else 19878))
    if args.dialog:
        from desktop.wizard import main as run_dialog
        sys.exit(run_dialog(target))
    asyncio.run(serve(target))


if __name__ == "__main__":
    main()
