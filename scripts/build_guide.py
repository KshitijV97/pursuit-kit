"""Build the static connection guide from explicitly reviewed release inputs.

Only enabled workspace origins appear in the generated HTML, public constants
and readiness CSP. The generated directory contains public instructions only.
"""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "guide"
REVIEWED_HOSTS = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:pages\.dev|onrender\.com|run\.app)")
SUPABASE_HOST = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.supabase\.co")
LOOPBACK = ("localhost", "127.0.0.1")
DEFAULT_PORTS = {"codex": 19877, "claude_code": 19878, "opencode": 19876}
GENERATED_FILE = re.compile(r"^(?:index\.html|404\.html|_headers|config\.js|"
                            r"connect\.[0-9a-f]{12}\.js|styles\.[0-9a-f]{12}\.css)$")


def validate_origin(value, label, *, allow_fixture=False, kind="reviewed"):
    if not value or value != value.strip() or value.endswith("/") or any(char.isspace() for char in value):
        raise ValueError(f"{label} must be an origin without whitespace or a trailing slash.")
    parts = urlsplit(value)
    if parts.username or parts.password or parts.query or parts.fragment or parts.path:
        raise ValueError(f"{label} cannot include credentials, a path, query or fragment.")
    if not parts.hostname:
        raise ValueError(f"{label} needs a hostname.")
    try:
        port = parts.port
    except ValueError:
        raise ValueError(f"{label} has an invalid port.") from None
    host = parts.hostname
    if host in LOOPBACK:
        if not allow_fixture:
            raise ValueError(f"{label} must use a reviewed HTTPS hostname.")
        if parts.scheme not in ("http", "https"):
            raise ValueError(f"{label} test fixture must use HTTP or HTTPS.")
        if port is None or not 1024 <= port <= 65535:
            raise ValueError(f"{label} test fixture needs an unprivileged loopback port.")
        return f"{parts.scheme}://{host}:{port}"
    if parts.scheme != "https":
        raise ValueError(f"{label} requires HTTPS.")
    if port is not None:
        raise ValueError(f"{label} cannot use an explicit port outside a test fixture.")
    if kind == "supabase":
        if not SUPABASE_HOST.fullmatch(host):
            raise ValueError(f"{label} must be a Supabase project origin.")
    elif not REVIEWED_HOSTS.fullmatch(host):
        raise ValueError(f"{label} must use a reviewed provider hostname.")
    if value != f"https://{host}":
        raise ValueError(f"{label} must be a lowercase HTTPS origin.")
    return value


def validate_ports(codex, claude_code, opencode):
    ports = {"codex": codex, "claude_code": claude_code, "opencode": opencode}
    for name, port in ports.items():
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            raise ValueError(f"The {name} callback port must be an unprivileged port.")
    if len(set(ports.values())) != len(ports):
        raise ValueError("Choose distinct callback ports for Codex, Claude Code and OpenCode.")
    return ports


def codex_callback(origin, port):
    from base64 import urlsafe_b64encode
    from hashlib import sha256
    resource = (origin + "/mcp").encode()
    callback_id = urlsafe_b64encode(sha256(resource).digest()[:9]).decode()
    return f"http://127.0.0.1:{port}/callback/{callback_id}"


def esc(value):
    return escape(str(value), quote=True)


def code_block(value):
    return f"<pre><code>{esc(value)}</code></pre>"


def client_card(title, body):
    return f'<article class="client-card"><h4>{esc(title)}</h4>{body}</article>'


def render_client_instructions(workspace, ports):
    origin, endpoint, kind = workspace["origin"], workspace["endpoint"], workspace["kind"]
    codex_port = ports["codex"]
    claude_port = ports["claude_code"]
    opencode_port = ports["opencode"]
    cards = []
    if kind == "google":
        cards.append(client_card("Codex", (
            '<ol class="steps"><li>Open <strong>Settings → MCP servers</strong>.</li>'
            '<li>Add a Streamable HTTP server named <code>pursuit-kit</code>.</li>'
            '<li>Paste the server address above, save and choose <strong>Authenticate</strong>.</li></ol>'
            '<p>Use a browser on the same computer as the client.</p>'
            '<p><a href="https://developers.openai.com/codex/mcp/">Codex MCP docs</a></p>')))
    else:
        toml = (f'[mcp_servers.pursuit-kit-hosted]\nurl = "{endpoint}"\n'
                'scopes = ["resume", "offline_access"]\nstartup_timeout_sec = 90\n\n'
                f'[mcp_servers.pursuit-kit-hosted.oauth]\ncallback_port = {codex_port}')
        cards.append(client_card("Codex", (
            '<p>Add this to <code>~/.codex/config.toml</code>:</p>' + code_block(toml) +
            '<p>Then sign in:</p>' + code_block("codex mcp login pursuit-kit-hosted") +
            f'<p>Keep callback port {codex_port} free. The fixed return address is '
            f'<code>{esc(codex_callback(origin, codex_port))}</code>.</p>')))
    if kind == "google":
        cards.append(client_card("Claude Code", (
            code_block(f"claude mcp add --scope user --transport http pursuit-kit {endpoint}") +
            '<p>Open <code>/mcp</code> in Claude Code, choose <code>pursuit-kit</code> and authenticate.</p>'
            '<p><a href="https://code.claude.com/docs/en/mcp">Claude Code MCP docs</a></p>')))
    else:
        cards.append(client_card("Claude Code", (
            code_block(f"claude mcp add --scope local --transport http --callback-port {claude_port} "
                       f"pursuit-kit-hosted {endpoint}") +
            f'<p>Open <code>/mcp</code> in Claude Code, choose <code>pursuit-kit-hosted</code> and '
            f'authenticate. Keep callback port {claude_port} free.</p>')))
    if kind == "google":
        cards.append(client_card("OpenCode", (
            code_block(f"opencode mcp add --global pursuit-kit --url {endpoint}\n"
                       "opencode mcp auth pursuit-kit") +
            '<p>Run both commands in a terminal on the computer with the browser. Then finish the '
            'browser sign-in.</p>')))
    else:
        snippet = {
            "mcp": {"servers": {"pursuit-kit": {
                "type": "remote", "url": endpoint,
                "oauth": {"redirect_uri": f"http://127.0.0.1:{opencode_port}/callback",
                          "callback_port": opencode_port}}}}}
        cards.append(client_card("OpenCode", (
            '<p>Merge this server entry into your OpenCode configuration. It pins the fixed callback port '
            f'{opencode_port}.</p>' + code_block(json.dumps(snippet, indent=2)) +
            '<p>Then run:</p>' + code_block("opencode mcp auth pursuit-kit") +
            '<p>Do not use a command that picks a different callback port; the email workspace accepts '
            'only this fixed return address.</p>')))
    cards.append(client_card("Antigravity", (
        '<p>Open <strong>Plugins → Installed → MCP Servers</strong>, add a custom server with the server '
        'address above and choose <strong>Automatic OAuth</strong>, then authenticate.</p>'
        '<p><a href="https://antigravity.google/docs/mcp/">Antigravity MCP docs</a></p>')))
    cards.append(client_card("Claude.ai", (
        '<p>Open <strong>Connectors</strong>, choose <strong>Add custom connector</strong>, enter '
        '<strong>Pursuit Kit</strong> and the server address above, then choose <strong>Connect</strong>.</p>')))
    cards.append(client_card("ChatGPT", (
        '<p>Open <strong>Plugins → + → Add custom MCP server</strong>, enter the server address above, '
        'and use OAuth and automatic registration. A workspace administrator may need to add it first.</p>')))
    cards.append(client_card("Gemini", (
        '<p>Open <strong>Connected Apps → Custom apps → Add a custom app</strong> and enter the server '
        'address above. Google limits this to eligible US personal accounts and the operator must enable '
        'the Gemini callback first.</p>')))
    return "".join(cards)


def render_harness(workspace):
    origin = workspace["origin"]
    auth = workspace.get("auth_origin", "")
    details = ""
    if auth:
        details = ('<p>Save these lines in <code>.pursuit-kit/harness.env</code> during installation:</p>'
                   + code_block(f"PURSUIT_ORIGIN={origin}\nPURSUIT_AUTH={auth}"))
    else:
        details = ('<p>During installation, use this workspace address for <code>PURSUIT_ORIGIN</code>. '
                   'Your operator provides the project’s Supabase Auth origin for <code>PURSUIT_AUTH</code>.</p>')
    return (
        '<section class="client-card harness-card" aria-labelledby="harness-title">'
        '<h3 id="harness-title">On a Mac: desktop harness</h3>'
        '<p>For Codex or Claude Code on macOS, the private Pursuit Kit dialog can handle account creation, '
        'email confirmation, authenticator setup and profile setup without pasting credentials into chat. '
        '<a href="https://github.com/KshitijV97/pursuit-kit/blob/main/docs/desktop-onboarding.md#install">'
        'Install the Mac harness</a>.</p>' + details +
        '<p>Then ask your assistant to start onboarding. The browser connection above also works without '
        'the harness.</p></section>')


def render_plugins(workspace):
    origin = workspace["origin"]
    return (
        '<section class="client-card plugins-card" aria-labelledby="plugins-title">'
        '<h3 id="plugins-title">Optional plugin packages</h3>'
        '<p>These ZIP files contain configuration for this server. You do not need one if you added '
        'the server address directly.</p>'
        f'<p><a href="{esc(origin)}/plugins/codex.zip">Codex plugin (.zip)</a> · '
        f'<a href="{esc(origin)}/plugins/claude-code.zip">Claude Code plugin (.zip)</a> · '
        f'<a href="{esc(origin)}/plugins/antigravity.zip">Antigravity plugin (.zip)</a></p></section>')


def render_selector(workspaces):
    options = []
    for index, workspace in enumerate(workspaces):
        checked = " checked" if index == 0 else ""
        options.append(
            '<label class="workspace-option">'
            f'<input type="radio" name="workspace" value="{esc(workspace["id"])}"{checked}>'
            f'<span><strong>{esc(workspace["label"])}</strong>'
            f'<span class="host">{esc(workspace["host"])}</span></span></label>')
    return (
        '<section class="panel" aria-labelledby="workspace-title">'
        '<h2 id="workspace-title">1. Choose your workspace</h2>'
        '<p>Each workspace is separate. A matching email does not link accounts or copy notes and resumes. '
        'A new email workspace cannot open existing Google resumes.</p>'
        f'<fieldset class="workspace-picker"><legend class="sr-only">Workspace</legend>{"".join(options)}</fieldset>'
        '<div class="readiness-controls">'
        '<button type="button" class="button" id="connect-button">Connect</button>'
        '<button type="button" class="button secondary" id="retry-button" hidden>Retry</button>'
        '</div>'
        '<p id="readiness-status" class="readiness-status" role="status" aria-live="polite" '
        'aria-atomic="true" data-state="idle">'
        '<span id="readiness-message">Choose a workspace or select Connect to check whether it is awake.</span>'
        '<span id="readiness-hint" hidden>Starting your workspace. You can copy the setup steps now.</span>'
        '</p></section>')


def render_workspace_panel(workspace, ports):
    ident = workspace["id"]
    kind = workspace["kind"]
    origin = workspace["origin"]
    endpoint = workspace["endpoint"]
    host = workspace["host"]
    label = workspace["label"]
    if kind == "google":
        note = ("Sign in with your verified Google account. Use the same Google account in each client to "
                "share one workspace. The first sign-in creates your own private workspace.")
    else:
        note = ("Create an account with your email and password, confirm your email, then verify an "
                "authenticator app code. Only confirmed emails can connect. A matching email on another "
                "workspace does not link or copy your data.")
    plugins = render_plugins(workspace) if kind == "google" else ""
    harness = render_harness(workspace) if kind == "email" else ""
    return (
        f'<section class="panel workspace-panel" data-workspace-panel="{esc(ident)}" '
        f'aria-labelledby="workspace-{esc(ident)}-title">'
        '<div class="workspace-heading">'
        f'<h2 id="workspace-{esc(ident)}-title">{esc(label)}</h2>'
        f'<span class="host">Server host: <code>{esc(host)}</code></span></div>'
        f'<p class="workspace-note">{esc(note)}</p>'
        '<div class="endpoint-box">'
        '<h3>Server address</h3>'
        '<div class="endpoint-row">'
        f'<code class="endpoint" id="endpoint-{esc(ident)}">{esc(endpoint)}</code>'
        f'<button type="button" class="button secondary copy-button" data-copy-target="endpoint-{esc(ident)}">'
        'Copy server address</button></div>'
        '<p class="copy-status" role="status" aria-live="polite"></p>'
        f'<p class="direct-option"><a href="{esc(origin)}/" target="_blank" rel="noopener">'
        f'Open {esc(label)} directly in your browser</a></p></div>'
        '<p>Keep <code>/mcp</code> at the end with no trailing slash. Your browser opens the sign-in and '
        'approval pages for this host.</p>'
        f'<div class="client-grid">{render_client_instructions(workspace, ports)}</div>'
        f'{plugins}{harness}</section>')


def public_constants(workspaces):
    return {
        "workspaces": [
            {key: workspace[key] for key in ("id", "kind", "label", "host", "origin", "endpoint")}
            for workspace in workspaces
        ]
    }


def build_workspaces(args):
    workspaces = []
    if args.google_origin:
        origin = validate_origin(args.google_origin, "google-origin", allow_fixture=args.test_fixture)
        workspaces.append({"id": "google", "kind": "google", "label": "Google workspace",
                           "host": urlsplit(origin).netloc, "origin": origin,
                           "endpoint": origin + "/mcp"})
    if args.email_origin:
        origin = validate_origin(args.email_origin, "email-origin", allow_fixture=args.test_fixture)
        auth = ""
        if args.email_auth_origin:
            auth = validate_origin(args.email_auth_origin, "email-auth-origin",
                                   allow_fixture=args.test_fixture, kind="supabase")
        workspaces.append({"id": "email", "kind": "email", "label": "Email workspace",
                           "host": urlsplit(origin).netloc, "origin": origin,
                           "endpoint": origin + "/mcp", "auth_origin": auth})
    if not workspaces:
        raise ValueError("Enable at least one workspace origin (google or email).")
    if args.email_auth_origin and not args.email_origin:
        raise ValueError("email-auth-origin requires an email workspace origin.")
    return workspaces


def build_guide(output, *, google_origin=None, email_origin=None, email_auth_origin=None,
                guide_origin=None, codex_port=19877, claude_code_port=19878,
                opencode_port=19876, test_fixture=False):
    output = Path(output)
    args = argparse.Namespace(
        google_origin=google_origin, email_origin=email_origin,
        email_auth_origin=email_auth_origin, guide_origin=guide_origin,
        codex_port=codex_port, claude_code_port=claude_code_port,
        opencode_port=opencode_port, test_fixture=test_fixture)
    workspaces = build_workspaces(args)
    ports = validate_ports(codex_port, claude_code_port, opencode_port)
    if guide_origin:
        validate_origin(guide_origin, "guide-origin", allow_fixture=test_fixture)
    canonical = ""
    if guide_origin:
        canonical = f'<link rel="canonical" href="{esc(guide_origin)}/">'
    resolved = output.resolve()
    if resolved in (ROOT.resolve(), SOURCE.resolve()) or SOURCE.resolve() in resolved.parents:
        raise ValueError("Choose an output directory outside the guide source.")
    if output.exists() and not output.is_dir():
        raise ValueError("The output path must be a directory.")
    output.mkdir(parents=True, exist_ok=True)
    for entry in output.iterdir():
        if entry.is_file() and GENERATED_FILE.fullmatch(entry.name):
            entry.unlink()

    styles = (SOURCE / "styles.css").read_text(encoding="utf-8")
    script = (SOURCE / "connect.js").read_text(encoding="utf-8")
    styles_hash = hashlib.sha256(styles.encode()).hexdigest()[:12]
    script_hash = hashlib.sha256(script.encode()).hexdigest()[:12]
    style_name = f"styles.{styles_hash}.css"
    script_name = f"connect.{script_hash}.js"
    style_href = "/" + style_name
    connect_src = "/" + script_name

    constants = public_constants(workspaces)
    config_js = ("window.PURSUIT_GUIDE_CONFIG = Object.freeze("
                 + json.dumps(constants, ensure_ascii=True, separators=(",", ":")) + ");\n")
    index_source = (SOURCE / "index.html").read_text(encoding="utf-8")
    replacements = {
        "{{STYLE_HREF}}": style_href,
        "{{CONNECT_SRC}}": connect_src,
        "{{WORKSPACE_SELECTOR}}": render_selector(workspaces),
        "{{WORKSPACE_PANELS}}": "".join(render_workspace_panel(ws, ports) for ws in workspaces),
        "{{CANONICAL}}": canonical,
    }
    index = index_source
    for placeholder, value in replacements.items():
        index = index.replace(placeholder, value)
    not_found = (SOURCE / "404.html").read_text(encoding="utf-8").replace("{{STYLE_HREF}}", style_href)
    connect_sources = [ws["origin"] for ws in workspaces]
    headers = ((SOURCE / "_headers").read_text(encoding="utf-8")
               .replace("{{CONNECT_SRC}}", " ".join(connect_sources))
               .replace("{{JS_HASH}}", script_hash)
               .replace("{{CSS_HASH}}", styles_hash))
    for name, content in ((style_name, styles), (script_name, script), ("config.js", config_js),
                          ("index.html", index), ("404.html", not_found),
                          ("_headers", headers)):
        if "{{" in content or "}}" in content:
            raise ValueError("Unreplaced template placeholder in generated guide.")
        (output / name).write_text(content, encoding="utf-8")
    return {"output": str(output), "workspaces": [ws["id"] for ws in workspaces],
            "files": sorted(entry.name for entry in output.iterdir())}


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Generated static directory")
    parser.add_argument("--google-origin", help="Reviewed public Google API origin (G)")
    parser.add_argument("--email-origin", help="Reviewed public email API origin (E)")
    parser.add_argument("--email-auth-origin", help="Email Supabase Auth origin for Mac harness instructions")
    parser.add_argument("--guide-origin", help="Reviewed Cloudflare Pages origin (P)")
    parser.add_argument("--codex-port", type=int, default=DEFAULT_PORTS["codex"])
    parser.add_argument("--claude-code-port", type=int, default=DEFAULT_PORTS["claude_code"])
    parser.add_argument("--opencode-port", type=int, default=DEFAULT_PORTS["opencode"])
    parser.add_argument("--test-fixture", action="store_true",
                        help="Allow explicit loopback test fixture origins with ports")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = build_guide(
            args.output, google_origin=args.google_origin, email_origin=args.email_origin,
            email_auth_origin=args.email_auth_origin, guide_origin=args.guide_origin,
            codex_port=args.codex_port, claude_code_port=args.claude_code_port,
            opencode_port=args.opencode_port, test_fixture=args.test_fixture)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Built guide for {len(result['workspaces'])} workspace(s) into {result['output']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
