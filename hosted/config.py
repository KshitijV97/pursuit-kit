from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
from os import environ
import re
from uuid import UUID
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    origin: str
    db_url: str
    supabase_url: str
    supabase_key: str
    cookie_key: str
    stripe_key: str
    stripe_price: str
    stripe_webhook: str
    claude_redirect: str = "https://claude.ai/api/mcp/auth_callback"
    recovery_email: bool = False
    chatgpt_redirect: str = "https://chatgpt.com/connector_platform_oauth_redirect"
    gemini_redirect: str = ""
    opencode_redirect: str = "http://127.0.0.1:19876/callback"

    owner_id: str = ""
    owner_email: str = ""
    google_login: bool = False
    codex_callback_port: int = 19877
    claude_code_callback_port: int = 19878

    @staticmethod
    def codex_callback(origin, port):
        # Codex DCR binds the callback path to the exact resource URL.
        resource = (origin + "/mcp").encode()
        callback_id = urlsafe_b64encode(sha256(resource).digest()[:9]).decode()
        return f"http://127.0.0.1:{port}/callback/{callback_id}"

    @property
    def codex_redirect(self):
        return self.codex_callback(self.origin, self.codex_callback_port)

    @property
    def claude_code_redirect(self):
        return f"http://localhost:{self.claude_code_callback_port}/callback"

    @property
    def callbacks(self):
        # Only exact operator-configured redirects. A Google redirect path may belong to another app.
        if not re.fullmatch(r"https://chatgpt\.com/(connector_platform_oauth_redirect|connector/oauth/[A-Za-z0-9_-]+)",
                            self.chatgpt_redirect):
            raise RuntimeError("Set CHATGPT_REDIRECT_URI to the exact production ChatGPT callback.")
        if self.gemini_redirect and not re.fullmatch(
                r"https://oauth-redirect\.googleusercontent\.com/[ar]/[A-Za-z0-9_-]+", self.gemini_redirect):
            raise RuntimeError("Set GEMINI_REDIRECT_URI to the exact production Google callback.")
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/callback", self.opencode_redirect) or not (
                1024 <= urlsplit(self.opencode_redirect).port <= 65535):
            raise RuntimeError("Set OPENCODE_REDIRECT_URI to a loopback callback on an unprivileged port.")
        ports = (urlsplit(self.opencode_redirect).port, self.codex_callback_port, self.claude_code_callback_port)
        if len(set(ports)) != 3 or any(not 1024 <= port <= 65535 for port in ports):
            raise RuntimeError("Choose distinct unprivileged ports for OpenCode, Codex and Claude Code.")
        entries = {self.codex_redirect: "Codex", self.claude_code_redirect: "Claude Code",
                   self.claude_redirect: "Claude", self.chatgpt_redirect: "ChatGPT",
                   self.opencode_redirect: "OpenCode"}
        if self.gemini_redirect:
            entries[self.gemini_redirect] = "Gemini"
        if len(entries) != 5 + bool(self.gemini_redirect):
            raise RuntimeError("Each connector needs a distinct callback.")
        return entries

    @classmethod
    def from_env(cls):
        keys = ("PUBLIC_URL", "DATABASE_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY",
                "HOSTED_COOKIE_KEY", "STRIPE_TEST_SECRET_KEY", "STRIPE_TEST_PRICE_ID", "STRIPE_TEST_WEBHOOK_SECRET")
        values = {key: environ.get(key, "") for key in keys}
        values["PUBLIC_URL"] = values["PUBLIC_URL"] or environ.get("RENDER_EXTERNAL_URL", "")
        owner = environ.get("PURSUIT_OWNER_ID", "").strip()
        email = environ.get("PURSUIT_OWNER_EMAIL", "").strip().lower()
        if bool(owner) != bool(email) or (email and not re.fullmatch(r"[^@\s]+@[^@\s]+", email)):
            raise RuntimeError("Configure both PURSUIT_OWNER_ID and PURSUIT_OWNER_EMAIL for private access.")
        if owner and owner != "signup":
            owner = str(UUID(owner))
        missing = [key for key, value in values.items() if not value and not (owner and key.startswith("STRIPE_"))]
        if missing:
            raise RuntimeError("Set hosted configuration: " + ", ".join(missing))
        def callback_port(key, default):
            value = environ.get(key) or str(default)
            if not re.fullmatch(r"[0-9]{1,5}", value):
                raise RuntimeError(f"Set {key} to a numeric loopback port.")
            return int(value)

        settings = cls(*(values[key] for key in keys),
                       owner_id=owner, owner_email=email,
                       codex_callback_port=callback_port("CODEX_CALLBACK_PORT", cls.codex_callback_port),
                       claude_code_callback_port=callback_port("CLAUDE_CODE_CALLBACK_PORT", cls.claude_code_callback_port),
                       google_login=environ.get("GOOGLE_LOGIN_ENABLED") == "true",
                       claude_redirect=environ.get("CLAUDE_REDIRECT_URI", "https://claude.ai/api/mcp/auth_callback"),
                       chatgpt_redirect=environ.get("CHATGPT_REDIRECT_URI") or cls.chatgpt_redirect,
                       gemini_redirect=environ.get("GEMINI_REDIRECT_URI", ""),
                       opencode_redirect=environ.get("OPENCODE_REDIRECT_URI") or cls.opencode_redirect,
                       recovery_email=environ.get("RECOVERY_EMAIL_ENABLED") == "true")
        origin = urlsplit(settings.origin)
        if origin.path or origin.query or origin.fragment or origin.username or not origin.hostname:
            raise RuntimeError("PUBLIC_URL must be an origin without a trailing slash.")
        if origin.scheme != "https" and not (origin.scheme == "http" and origin.hostname in ("localhost", "127.0.0.1")):
            raise RuntimeError("PUBLIC_URL requires HTTPS outside localhost.")
        if origin.scheme == "https" and not settings.db_url.startswith(("postgresql://", "postgresql+psycopg://")):
            raise RuntimeError("Public deployments require persistent Postgres storage.")
        if not owner and not settings.stripe_key.startswith(("sk_test_", "rk_test_")):
            raise RuntimeError("Use a Stripe test-mode key.")
        if not owner and not (settings.stripe_price.startswith("price_") and settings.stripe_webhook.startswith("whsec_")):
            raise RuntimeError("Set a Stripe price ID and test webhook signing secret.")
        if not settings.supabase_url.startswith("https://") or settings.supabase_url.endswith("/"):
            raise RuntimeError("SUPABASE_URL must be the Supabase HTTPS origin without a trailing slash.")
        redirect = urlsplit(settings.claude_redirect)
        if redirect.scheme != "https" or not redirect.hostname or redirect.username or redirect.fragment:
            raise RuntimeError("Configure an exact HTTPS callback for Claude.")
        return settings
