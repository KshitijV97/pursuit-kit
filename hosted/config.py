from dataclasses import dataclass
from os import environ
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

    @classmethod
    def from_env(cls):
        keys = ("PUBLIC_URL", "DATABASE_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY",
                "HOSTED_COOKIE_KEY", "STRIPE_TEST_SECRET_KEY", "STRIPE_TEST_PRICE_ID", "STRIPE_TEST_WEBHOOK_SECRET")
        values = {key: environ.get(key, "") for key in keys}
        values["PUBLIC_URL"] = values["PUBLIC_URL"] or environ.get("RENDER_EXTERNAL_URL", "")
        missing = [key for key, value in values.items() if not value]
        if missing:
            raise RuntimeError("Set hosted configuration: " + ", ".join(missing))
        settings = cls(*(values[key] for key in keys),
                       claude_redirect=environ.get("CLAUDE_REDIRECT_URI", "https://claude.ai/api/mcp/auth_callback"),
                       recovery_email=environ.get("RECOVERY_EMAIL_ENABLED") == "true")
        origin = urlsplit(settings.origin)
        if origin.path or origin.query or origin.fragment or origin.username or not origin.hostname:
            raise RuntimeError("PUBLIC_URL must be an origin without a trailing slash.")
        if origin.scheme != "https" and not (origin.scheme == "http" and origin.hostname in ("localhost", "127.0.0.1")):
            raise RuntimeError("PUBLIC_URL requires HTTPS outside localhost.")
        if origin.scheme == "https" and not settings.db_url.startswith(("postgresql://", "postgresql+psycopg://")):
            raise RuntimeError("Public deployments require persistent Postgres storage.")
        if not settings.stripe_key.startswith(("sk_test_", "rk_test_")):
            raise RuntimeError("Use a Stripe test-mode key.")
        if not settings.stripe_price.startswith("price_") or not settings.stripe_webhook.startswith("whsec_"):
            raise RuntimeError("Set a Stripe price ID and test webhook signing secret.")
        if not settings.supabase_url.startswith("https://") or settings.supabase_url.endswith("/"):
            raise RuntimeError("SUPABASE_URL must be the Supabase HTTPS origin without a trailing slash.")
        redirect = urlsplit(settings.claude_redirect)
        if redirect.scheme != "https" or not redirect.hostname or redirect.username or redirect.fragment:
            raise RuntimeError("Configure an exact HTTPS callback for Claude.")
        return settings
