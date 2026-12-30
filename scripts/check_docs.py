"""Check that relative links and heading anchors in the Markdown docs resolve."""
from pathlib import Path
import re
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r"^[ \t]*```.*?^[ \t]*```[ \t]*$", re.M | re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")
EXTERNAL = re.compile(r"[a-z][a-z0-9+.-]*:", re.I)


def anchors(markdown):
    """Follow GitHub's heading slugs, including numbered duplicates."""
    found = set()
    seen = {}
    for heading in re.findall(r"^#{1,6} +(.+?) *$", FENCE.sub("", markdown), re.M):
        heading = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", heading)
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found


def broken_links(root):
    pages = [*root.glob("*.md"), *(root / "docs").rglob("*.md"), *(root / ".github").glob("*.md")]
    problems = []
    for page in sorted(pages):
        for link in LINK.findall(FENCE.sub("", page.read_text(encoding="utf-8"))):
            if EXTERNAL.match(link):
                continue
            path, _, anchor = unquote(link).partition("#")
            target = page.parent / path if path else page
            if not target.exists():
                problems.append(f"{page.relative_to(root)}: missing file {link}")
            elif anchor and target.suffix == ".md" and anchor not in anchors(target.read_text(encoding="utf-8")):
                problems.append(f"{page.relative_to(root)}: missing heading {link}")
    return problems


if __name__ == "__main__":
    issues = broken_links(ROOT)
    print("\n".join(issues) or "All relative links resolve.")
    raise SystemExit(bool(issues))
