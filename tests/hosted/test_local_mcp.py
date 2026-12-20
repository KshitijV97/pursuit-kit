"""The desktop bridge should work without a provider call, even with a saved Go key."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app import Library, new_server
from tests.fixtures import JOB, OUTPUT, PROFILE


class DesktopWorkflow(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_draft_with_client_compute(self):
        for client in ("OpenCode", "Codex", "Claude Code"):
            with self.subTest(client=client):
                await self.check_client(client)

    async def check_client(self, client):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = Library(root)
            library.save_profile(PROFILE)
            library.write("settings.json", {"key": "fixture-key"})
            calls = []
            with new_server(0, root, model_call=lambda *a, **kw: calls.append(a)) as server:
                Thread(target=server.serve_forever, daemon=True).start()
                try:
                    await self.exercise(server.server_port, client)
                finally:
                    server.shutdown()
            self.assertFalse(calls)
            self.assertEqual(library.list_items("runs")[0]["client"], client)

    async def exercise(self, port, client):
        command = ["local_mcp.py", "--port", str(port)]
        if client != "OpenCode":
            command.extend(["--client", client])
        args = StdioServerParameters(command=sys.executable, args=command)
        async with stdio_client(args) as (read, write), ClientSession(read, write) as session:
            info = await session.initialize()
            self.assertIn("active chat model", info.instructions)
            self.assertEqual(len((await session.list_tools()).tools), 7)

            async def call(name, **kwargs):
                result = await session.call_tool(name, kwargs)
                self.assertFalse(result.isError, result)
                data = result.structuredContent or json.loads(result.content[0].text)
                self.assertNotIn("fixture-key", str(data))
                self.assertNotIn(PROFILE["contact"], str(data))
                return data

            workspace = await call("open_workspace")
            self.assertEqual(workspace["compute"]["client"], client)
            self.assertEqual(workspace["compute"]["pursuit_kit_model_calls"], 0)
            view = await call("review_career")
            view = await call("import_career", kind="LinkedIn", label="Export", revision=view["revision"],
                              group=view["groups"][0]["id"], content="Built a scheduler for 4 services using Python.")
            self.assertTrue(view["pending"][0]["conflict"])
            await call("resolve_career", revision=view["revision"], id=view["pending"][0]["id"],
                       value=view["pending"][0]["options"][0]["value"])
            context = await call("prepare_resume", job_description=JOB)
            self.assertEqual(context["compute"]["client"], client)
            draft = await call("submit_resume", job_description=JOB, role_label="Example", bullets=OUTPUT["bullets"])
            self.assertEqual(draft["preview"][0]["text"], OUTPUT["bullets"][0]["text"])
