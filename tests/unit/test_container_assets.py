"""Static checks for the runtime image inputs and allowlisted build context."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ContainerAssets(unittest.TestCase):
    def test_dockerfile_is_pinned_non_root_and_explicit(self):
        dockerfile = (ROOT / "Dockerfile").read_text()
        self.assertRegex(dockerfile, r"FROM python:3\.12-slim-bookworm@sha256:[0-9a-f]{64}")
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", dockerfile)
        self.assertIn("PYTHONUNBUFFERED=1", dockerfile)
        self.assertIn("requirements-hosted.txt", dockerfile)
        self.assertNotIn("requirements-test.txt", dockerfile)
        self.assertNotIn("requirements-harness.txt", dockerfile)
        self.assertNotRegex(dockerfile, r"(?m)^COPY \. ")
        self.assertRegex(dockerfile, r"(?m)^USER 10001:10001$")
        self.assertIn(
            'CMD ["sh", "-c", "exec python -m uvicorn hosted.web:create_app --factory '
            '--host 0.0.0.0 --port \\"${PORT:-8080}\\" --workers 1 --no-access-log"]',
            dockerfile)
        for name in ("app.py", "career.py", "chat_tools.py", "job_match.py", "resume_docx.py",
                     "hosted/web.py", "hosted/bootstrap.py", "hosted/store.py", "hosted/logs.py",
                     "hosted/prod-ca-2021.crt", "static/"):
            self.assertIn(name, dockerfile)
        copy_lines = "\n".join(line for line in dockerfile.splitlines() if line.startswith("COPY "))
        for excluded in ("desktop", "tests", "docs", ".git", ".env", "career-notes",
                         "scripts", "local_mcp.py", "harness_mcp.py"):
            self.assertNotIn(excluded, copy_lines)

    def test_dockerignore_allowlist_excludes_private_and_unused_paths(self):
        ignore = (ROOT / ".dockerignore").read_text().splitlines()
        entries = {line.strip() for line in ignore if line.strip() and not line.startswith("#")}
        self.assertTrue(any(line.strip() == "*" for line in ignore))
        for needed in ("!app.py", "!career.py", "!chat_tools.py", "!job_match.py",
                       "!resume_docx.py", "!requirements-hosted.txt", "!hosted/",
                       "!hosted/*.py", "!hosted/prod-ca-2021.crt", "!static/", "!static/*"):
            self.assertIn(needed, entries)
        for denied in (".git", ".env", ".env.*", ".pursuit-kit", ".venv",
                       "career-notes.md", "test-results", "tests", "docs", "desktop"):
            self.assertIn(denied, entries)
        self.assertFalse(any(entry.startswith("!tests") or entry.startswith("!docs")
                             or entry.startswith("!.env") or entry.startswith("!.pursuit-kit")
                             for entry in entries))

    def test_smoke_script_has_no_real_credentials_or_secret_printing(self):
        source = (ROOT / "scripts" / "smoke_container.py").read_text()
        self.assertIn("--read-only", source)
        self.assertIn('--tmpfs", "/tmp:rw,noexec,nosuid,size=16m"', source)
        self.assertIn('"PORT"', source)
        self.assertIn("canary-secret", source)
        self.assertIn("missing_tls_material_failed_closed", source)
        self.assertNotRegex(source, r"sk_(?:live|test)_[A-Za-z0-9]{8,}")
        self.assertNotIn("SUPABASE_SERVICE_ROLE", source)


if __name__ == "__main__":
    unittest.main()
