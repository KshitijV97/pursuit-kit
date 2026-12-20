"""Test the shell installer without touching real clients or credentials."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class InstallerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="kit installer ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        (self.root / ".pursuit-kit").mkdir()
        self.script = self.root / "scripts/install-harness.sh"
        shutil.copy(Path(__file__).resolve().parents[2] / "scripts/install-harness.sh", self.script)
        self.config = self.root / ".pursuit-kit/harness.env"
        self.config.write_text("PURSUIT_ORIGIN=https://sample.example.org\nPURSUIT_AUTH=https://test.supabase.co\n")
        for cli in ("codex", "claude"):
            f = self.root / cli
            f.write_text("""#!/bin/bash
name=$(basename "$0")
if [[ $2 = get ]]; then test -f "$name.saved"; exit $?; fi
printf '%s\\n' "$@" >> "$name.saved"
""")
            f.chmod(0o700)

    def install(self, *args):
        env = dict(PATH=f"{self.root}:/bin:/usr/bin", HARNESS_PYTHON=shutil.which("true", path="/usr/bin:/bin"))
        return subprocess.run(["bash", self.script, *args], env=env, cwd=self.root.parent, capture_output=True)

    def test_client_scope_paths_and_repeat(self):
        self.assertEqual(self.install("claude").returncode, 0)
        self.assertFalse((self.root / "codex.saved").exists())
        for _ in range(2):
            self.assertEqual(self.install().returncode, 0)
        for cli, name in (("claude", "Claude Code"), ("codex", "Codex")):
            args = (self.root / (cli + ".saved")).read_text().splitlines()
            self.assertEqual(args.count("add"), 1)
            self.assertIn(str(self.root / "harness_mcp.py"), args)
            self.assertEqual(args[args.index("--client") + 1], name)
            self.assertEqual("local" in args, cli == "claude")

    def test_reject_unknown_config_without_execution(self):
        self.config.write_text("touch unexpected\n")
        self.assertEqual(self.install().returncode, 2)
        self.assertFalse((self.root / "unexpected").exists())
        self.assertFalse((self.root / "codex.saved").exists())
