"""Validate generated static connection guide files, links and HTTP headers."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

HEADER = re.compile(r"^([A-Za-z0-9-]+):\s*(.+)$")
HASHED = re.compile(r"^(?:connect\.[0-9a-f]{12}\.js|styles\.[0-9a-f]{12}\.css)$")


def parse_headers(path):
    rules = {}
    current = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        if not raw.startswith((" ", "\t")):
            current = raw.strip()
            rules.setdefault(current, {})
            continue
        match = HEADER.match(raw.strip())
        if not match or current is None:
            raise ValueError("Malformed _headers rule")
        rules[current][match.group(1).lower()] = match.group(2).strip()
    return rules


def parse_config(directory):
    source = (directory / "config.js").read_text(encoding="utf-8")
    prefix = "window.PURSUIT_GUIDE_CONFIG = Object.freeze("
    if not source.startswith(prefix) or not source.rstrip().endswith(");"):
        raise ValueError("Invalid config.js wrapper")
    return json.loads(source[len(prefix):source.rstrip().rindex(");")])


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.scripts = []
        self.stylesheets = []
        self.links = []
        self.problems = []
        self.tags = []
        self.in_script = False
        self.script_data = []
        self.heading = None
        self.headings = []
        self.current_heading = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.append((tag, values))
        if values.get("id"):
            self.ids.add(values["id"])
        for name, value in attrs:
            if name.lower().startswith("on"):
                self.problems.append(f"inline event handler on <{tag}>")
            if name.lower() == "style":
                self.problems.append(f"inline style attribute on <{tag}>")
            if value and "javascript:" in value.lower():
                self.problems.append(f"javascript URL on <{tag}>")
        if tag == "script":
            if "src" not in values:
                self.problems.append("inline script tag")
            else:
                self.scripts.append(values["src"])
            self.in_script = True
        if tag == "link" and "stylesheet" in values.get("rel", "").split():
            self.stylesheets.append(values.get("href", ""))
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        if tag == "form":
            self.problems.append("form tag should not appear")
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.current_heading = [tag, ""]

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
        if self.current_heading and tag == self.current_heading[0]:
            self.headings.append((tag, self.current_heading[1].strip()))
            self.current_heading = None

    def handle_data(self, data):
        if self.in_script and data.strip():
            self.problems.append("inline script content")
        if self.current_heading is not None:
            self.current_heading[1] += data


def check_html(directory, path, workspaces):
    problems = []
    parser = Links()
    try:
        parser.feed(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"{path.name}: {exc}"]
    problems.extend(f"{path.name}: {problem}" for problem in parser.problems)
    text = path.read_text(encoding="utf-8")
    if "{{" in text or "}}" in text:
        problems.append(f"{path.name}: unreplaced template placeholder")
    if path.name == "index.html":
        if not parser.headings or parser.headings[0] != ("h1", "Connect your AI client"):
            problems.append("index.html: first heading must be Connect your AI client")
        if "Clone and start the local app" not in text:
            problems.append("index.html: missing local option")
    for asset in parser.scripts + parser.stylesheets:
        if not asset.startswith("/") or asset.startswith("//"):
            problems.append(f"{path.name}: non-local asset reference {asset}")
            continue
        local = directory / asset.lstrip("/")
        if not local.is_file():
            problems.append(f"{path.name}: missing local asset {asset}")
        if asset.startswith("/") and not asset.endswith((".js", ".css")):
            problems.append(f"{path.name}: unexpected asset type {asset}")
    for href in parser.links:
        parts = urlsplit(href)
        if parts.scheme in ("http", "https"):
            if parts.scheme != "https":
                problems.append(f"{path.name}: insecure external link")
            continue
        if href.startswith("//"):
            problems.append(f"{path.name}: protocol-relative link")
            continue
        if href.startswith("#"):
            if href[1:] and href[1:] not in parser.ids:
                problems.append(f"{path.name}: missing anchor target {href}")
            continue
        if not href.startswith("/") or ".." in Path(href).parts:
            problems.append(f"{path.name}: non-local link {href}")
            continue
        local = directory / href.lstrip("/").split("#", 1)[0].split("?", 1)[0]
        if href == "/":
            if not (directory / "index.html").is_file():
                problems.append(f"{path.name}: missing root document")
        elif not local.is_file():
            problems.append(f"{path.name}: missing link target {href}")
    kinds = {item["kind"] for item in workspaces}
    if "email" not in kinds and "PURSUIT_ORIGIN=" in text:
        problems.append(f"{path.name}: harness instructions shown without email workspace")
    if "google" not in kinds and "/plugins/" in text:
        problems.append(f"{path.name}: plugin links shown without Google workspace")
    return problems


def check_guide(directory):
    directory = Path(directory)
    problems = []
    if not directory.is_dir():
        return ["Guide output directory does not exist."]
    required = {"index.html", "404.html", "_headers", "config.js"}
    for name in sorted(required):
        if not (directory / name).is_file():
            problems.append(f"missing {name}")
    if problems:
        return problems
    try:
        config = parse_config(directory)
        workspaces = config["workspaces"]
        if not isinstance(workspaces, list) or not workspaces:
            raise ValueError("config has no workspaces")
        ids = set()
        for item in workspaces:
            if item["id"] in ids or item["kind"] != item["id"] or item["id"] not in ("google", "email"):
                raise ValueError("invalid workspace entry")
            ids.add(item["id"])
            origin = item["origin"]
            if urlsplit(origin).scheme != "https" and not (
                    urlsplit(origin).scheme == "http" and urlsplit(origin).hostname in ("localhost", "127.0.0.1")):
                raise ValueError("invalid workspace origin")
            if item["endpoint"] != origin + "/mcp":
                raise ValueError("invalid endpoint")
            if item["host"] != urlsplit(origin).netloc:
                raise ValueError("invalid host")
            if item["label"] not in ("Google workspace", "Email workspace"):
                raise ValueError("invalid label")
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return ["config.js is invalid or has unexpected workspace fields"]
    for name in ("index.html", "404.html"):
        problems.extend(check_html(directory, directory / name, workspaces))
    try:
        rules = parse_headers(directory / "_headers")
    except (ValueError, OSError):
        return problems + ["_headers could not be parsed"]
    if "/*" not in rules:
        problems.append("_headers missing /* rule")
    global_headers = rules.get("/*", {})
    policy = global_headers.get("content-security-policy", "")
    directives = {}
    for part in policy.split(";"):
        tokens = part.strip().split()
        if tokens:
            directives[tokens[0]] = tokens[1:]
    expected_origins = [item["origin"] for item in workspaces]
    if directives.get("connect-src") != expected_origins:
        problems.append("CSP connect-src does not exactly match enabled workspace origins")
    if directives.get("default-src") != ["'none'"]:
        problems.append("CSP default-src must be 'none'")
    if directives.get("script-src") != ["'self'"] or directives.get("style-src") != ["'self'"]:
        problems.append("CSP script/style must be self-hosted only")
    for name in ("frame-ancestors", "base-uri", "form-action", "object-src"):
        if directives.get(name) != ["'none'"]:
            problems.append(f"CSP {name} must be 'none'")
    for token in ("*", "'unsafe-inline'", "'unsafe-eval'", "data:", "blob:"):
        if token in policy:
            problems.append(f"CSP contains forbidden token {token}")
    if global_headers.get("referrer-policy") != "no-referrer":
        problems.append("Referrer-Policy must be no-referrer")
    if global_headers.get("x-content-type-options") != "nosniff":
        problems.append("X-Content-Type-Options must be nosniff")
    if global_headers.get("x-frame-options") != "DENY":
        problems.append("X-Frame-Options must be DENY")
    for name in ("index.html", "404.html"):
        text = (directory / name).read_text(encoding="utf-8")
        for match in re.finditer(r'(?:src|href)="(/[^"]+\.(?:js|css))"', text):
            asset = match.group(1).lstrip("/")
            if not (directory / asset).is_file():
                problems.append(f"{name}: referenced asset {asset} is missing")
    referenced_js = {path.name for path in directory.glob("connect.*.js")}
    referenced_css = {path.name for path in directory.glob("styles.*.css")}
    if len(referenced_js) != 1 or len(referenced_css) != 1:
        problems.append("expected one content-hashed JS and CSS asset")
    assets = [path.name for path in directory.iterdir() if path.is_file() and HASHED.fullmatch(path.name)]
    if len(assets) != 2:
        problems.append("unexpected hashed asset count")
    for path in ("/", "/index.html", "/404.html", "/config.js"):
        if rules.get(path, {}).get("cache-control") != "no-cache":
            problems.append(f"_headers {path} must use Cache-Control: no-cache")
    for path, name in (("/" + next(iter(referenced_js), ""), next(iter(referenced_js), "")),
                       ("/" + next(iter(referenced_css), ""), next(iter(referenced_css), ""))):
        if not name or rules.get(path, {}).get("cache-control") != "public, max-age=31536000, immutable":
            problems.append(f"_headers {path} must cache the hashed asset immutably")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args(argv)
    problems = check_guide(args.directory)
    if problems:
        print("\n".join(problems))
        return 1
    print("Guide artifacts, links and headers are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
