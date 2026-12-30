from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.check_docs import anchors, broken_links


class CheckDocs(TestCase):
    def check(self, readme, guide="# Guide\n"):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs").mkdir()
            (root / "README.md").write_text(readme)
            (root / "docs" / "guide.md").write_text(guide)
            return broken_links(root)

    def test_accepts_files_headings_and_external_links(self):
        readme = "# Start\n[a](docs/guide.md#set-up) [b](#start) [c](https://example.com/x#y) [d](docs/)\n"
        self.assertEqual(self.check(readme, "## Set up\n"), [])

    def test_reports_missing_files_and_headings(self):
        self.assertEqual(self.check("[a](docs/gone.md) [b](docs/guide.md#gone)\n"),
                         ["README.md: missing file docs/gone.md", "README.md: missing heading docs/guide.md#gone"])

    def test_ignores_code_blocks(self):
        self.assertEqual(self.check("```md\n[a](gone.md)\n```\n"), [])
        self.assertEqual(anchors("```sh\n# comment\n```\n# Real\n# Real\n"), {"real", "real-1"})
