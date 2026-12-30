"""Build small, credential-free remote MCP plugin packages for this deployment."""
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED


def plugin_archive(origin, client):
    manifest = {"name": "pursuit-kit", "version": "1.0.0",
                "description": "Turn career evidence and a job posting into a reviewed PDF or Word resume."}
    endpoint = origin + "/mcp"
    if client == "codex":
        schema = "https://agent-plugins.org/schemas/1.0.0/"
        auth = {"type": "oauth", "authorizationUrl": origin + "/authorize", "tokenUrl": origin + "/token",
                "registrationUrl": origin + "/register", "client": {"mode": "dcr"},
                "baseScopes": ["resume", "offline_access"]}
        server = {"type": "streamable-http", "url": endpoint, "extensions": {"com.openai": {"auth": auth}}}
        files = {"plugin.json": {"$schema": schema + "plugin.schema.json", **manifest},
                 "mcp.json": {"$schema": schema + "mcp.schema.json", "mcpServers": {"pursuit-kit": server}}}
    elif client == "claude-code":
        files = {".claude-plugin/plugin.json": {**manifest, "author": {"name": "Pursuit Kit contributors"},
                                               "license": "Apache-2.0"},
                 ".mcp.json": {"mcpServers": {"pursuit-kit": {"type": "http", "url": endpoint}}}}
    elif client == "antigravity":
        files = {"plugin.json": {"$schema": "https://antigravity.google/schemas/v1/plugin.json",
                                 "displayName": "Pursuit Kit", **manifest},
                 "mcp_config.json": {"mcpServers": {"pursuit-kit": {"serverUrl": endpoint}}}}
    else:
        return None

    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("README.md", f"""# Pursuit Kit

Connect your AI client to {endpoint} and sign in with Google. Check the server address
and requested permissions before allowing access. Your AI client writes the resume.
The hosted service saves your career notes and drafts. Ask to review the evidence
for each claim before approving a revision and requesting PDF or Word downloads.
Keep download links private. Disconnect the client in your workspace to revoke access.
""")
        for filename, payload in files.items():
            archive.writestr(filename, json.dumps(payload, indent=2) + "\n")
    return buffer.getvalue()
