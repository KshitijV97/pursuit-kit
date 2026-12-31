"""Allowlisted structured events and privacy-preserving log filters.

Events carry only operation, status class, latency bucket, revision and a
random correlation ID. Request paths, queries, cookies, headers, form fields,
payloads and raw exception text never enter these records.
"""
import json
import logging
import os
from pathlib import Path
import re
import secrets
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[1]

EVENT_LOGGER = "pursuit.events"
OPERATION = re.compile(r"[a-z][a-z0-9_]{0,63}")
REVISION = re.compile(r"[A-Za-z0-9._-]{1,64}")
CORRELATION = re.compile(r"[0-9a-f]{16}")
NOISY_LOGGERS = ("httpx", "httpcore", "mcp", "uvicorn.access", "uvicorn.error", "starlette")
PREFIXES = (
    ("/health", "health"), ("/ready", "readiness"), ("/.well-known/", "discovery"),
    ("/mcp", "mcp"), ("/register", "oauth_register"), ("/authorize", "oauth_authorize"),
    ("/token", "oauth_token"), ("/revoke", "oauth_revoke"), ("/connect", "connect"),
    ("/sign-in", "sign_in"), ("/sign-up", "sign_up"), ("/authenticator", "authenticator"),
    ("/reset-password", "reset_password"), ("/activate", "account_activate"),
    ("/profile", "profile"), ("/career", "career"), ("/runs/", "resume_review"),
    ("/download/", "download"), ("/print/", "export_pdf"), ("/docx/", "export_docx"),
    ("/account/data", "account_export"), ("/plugins/", "plugin"), ("/billing/", "billing"),
    ("/style.css", "asset"), ("/resume.css", "asset"), ("/print.js", "asset"),
    ("/career.js", "asset"), ("/privacy", "privacy"),
)


class AllowlistFilter(logging.Filter):
    """Keep only our structured events and fixed-format auth failures."""

    def filter(self, record):
        return getattr(record, "pursuit_safe", False) or record.name == "hosted.identity"


class RedactExceptions(logging.Filter):
    """Replace exception text and tracebacks with the exception type and code location.

    Exception messages can contain query parameters, tokens or career data, so
    the server's own error logger must never print them.
    """

    def filter(self, record):
        if not record.exc_info and not record.exc_text:
            return True
        kind, _, trace = record.exc_info if isinstance(record.exc_info, tuple) else (None, None, None)
        frames = traceback.extract_tb(trace) if trace else []
        # Prefer our own code over the library frame that finally raised.
        own = [frame for frame in frames if Path(frame.filename).is_relative_to(ROOT)
               and "site-packages" not in Path(frame.filename).parts]
        frame = (own or frames or [None])[-1]
        place = f"{Path(frame.filename).name}:{frame.lineno}" if frame else "unknown"
        record.msg = f"Unhandled exception type={kind.__name__ if kind else 'unknown'} at={place}"
        record.args, record.exc_info, record.exc_text, record.stack_info = (), None, None, None
        return True


def latency_bucket(milliseconds):
    try:
        value = float(milliseconds)
    except (TypeError, ValueError):
        return "unknown"
    if value != value or value < 0:
        return "unknown"
    for limit in (50, 100, 250, 500, 1000, 2500, 5000):
        if value < limit:
            return f"<{limit}ms"
    return ">=5000ms"


def operation_for_path(path):
    if path == "/":
        return "home"
    for prefix, operation in PREFIXES:
        if path == prefix or path.startswith(prefix + "/") or (prefix.endswith("/") and path.startswith(prefix)):
            return operation
    return "other"


def emit_event(operation, *, status, duration_ms, revision=None, correlation_id=None):
    name = operation if isinstance(operation, str) and OPERATION.fullmatch(operation) else "unknown"
    try:
        code = int(status)
    except (TypeError, ValueError):
        code = 0
    status_class = f"{code // 100}xx" if 100 <= code <= 599 else "unknown"
    revision = os.environ.get("K_REVISION", "") if revision is None else revision
    rev = revision if isinstance(revision, str) and REVISION.fullmatch(revision) else "unknown"
    cid = correlation_id if isinstance(correlation_id, str) and CORRELATION.fullmatch(correlation_id) else None
    if cid is None:
        cid = secrets.token_hex(8)
    payload = {
        "operation": name,
        "status_class": status_class,
        "latency_bucket": latency_bucket(duration_ms),
        "revision": rev,
        "correlation_id": cid,
    }
    logging.getLogger(EVENT_LOGGER).info(
        json.dumps(payload, separators=(",", ":"), sort_keys=True),
        extra={"pursuit_safe": True})


def configure_logging():
    logging.getLogger(EVENT_LOGGER).setLevel(logging.INFO)
    event_logger = logging.getLogger(EVENT_LOGGER)
    if not any(isinstance(item, AllowlistFilter) for item in event_logger.filters):
        event_logger.addFilter(AllowlistFilter())
    for name in NOISY_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(logging.WARNING)
        for handler in logger.handlers:
            if not any(isinstance(item, AllowlistFilter) for item in handler.filters):
                handler.addFilter(AllowlistFilter())
    # Uvicorn's own handler prints unhandled exceptions and does not reach the root logger.
    for name in ("uvicorn", "uvicorn.error"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(item, RedactExceptions) for item in handler.filters):
                handler.addFilter(RedactExceptions())
    root = logging.getLogger()
    for handler in root.handlers:
        if not any(isinstance(item, AllowlistFilter) for item in handler.filters):
            handler.addFilter(AllowlistFilter())


class RequestEvents:
    """Emit one allowlisted event per HTTP request without paths or queries."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = monotonic()
        status = [500]

        async def record(message):
            if message["type"] == "http.response.start":
                status[0] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record)
        finally:
            emit_event(operation_for_path(scope.get("path", "")), status=status[0],
                       duration_ms=(monotonic() - started) * 1000)
