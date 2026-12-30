"""Hosted Pursuit Kit website and authenticated multi-client MCP endpoint."""
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from html import escape
import base64
import career
from chat_tools import CAREER_ACCESS_HELP, INSTRUCTIONS, preview, register_resume_tools, register_tools
import json
import os
from secrets import compare_digest, token_urlsafe
from time import monotonic
from urllib.parse import quote, urlencode
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.routing import Mount, Route

from app import CAREER_TEMPLATE, PROFILE_FIELDS, ROOT, UserError, resume_html, resume_word, safe_link, text
from hosted.billing import BillingError, StripeBilling
from hosted.bootstrap import schema_ready, verify_shape
from hosted.config import Settings
from hosted.connector import WorkspaceOAuth, SCOPE, SCOPES
from hosted.exports import MIME, download_file, download_link
from hosted.identity import AuthRequestError, IdentityError, PasswordRejected, SupabaseIdentity, verify_google_session
from hosted.logs import RequestEvents, configure_logging
from hosted.passwords import MAX_LENGTH, MIN_LENGTH, password_error
from hosted.plugins import plugin_archive
from hosted.resumes import prepare, resume_view, review_saved, save_draft, set_baseline, update_draft, workspace
from hosted.store import Account, Run, database, private_owner


class SecurityHeaders:
    def __init__(self, app, callbacks):
        from urllib.parse import urlsplit

        self.app = app
        origins = " ".join(f"{url.scheme}://{url.netloc}" for url in map(urlsplit, callbacks))
        self.policy = ("default-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                       "form-action 'self' https://checkout.stripe.com https://billing.stripe.com "
                       + origins).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                names = {name.lower() for name, _ in headers}
                if b"cache-control" not in names:
                    headers.append((b"cache-control", b"no-store"))
                # Keep Origin on same-site form POSTs without sharing URLs externally.
                headers.extend([(b"referrer-policy", b"same-origin"),
                                (b"x-content-type-options", b"nosniff"),
                                (b"content-security-policy", self.policy + scope.get("callback_origin", b""))])
                message["headers"] = headers
            await send(message)
        await self.app(scope, receive, send_headers)


class Readiness:
    """Briefly cache readiness and coalesce simultaneous probes."""

    def __init__(self, check, *, check_timeout=5.0, success_ttl=10.0,
                 failure_ttl=(1.0, 2.0, 4.0, 5.0), clock=monotonic):
        self._check = check
        self.check_timeout = check_timeout
        self.success_ttl = success_ttl
        self.failure_ttl = failure_ttl
        self._clock = clock
        self._lock = asyncio.Lock()
        self._ok_until = 0.0
        self._fail_until = 0.0
        self._failures = 0

    async def ensure(self):
        now = self._clock()
        if now < self._ok_until:
            return True
        if now < self._fail_until:
            return False
        async with self._lock:
            now = self._clock()
            if now < self._ok_until:
                return True
            if now < self._fail_until:
                return False
            try:
                ready = await asyncio.wait_for(self._check(), timeout=self.check_timeout)
            except Exception:
                ready = False
            now = self._clock()
            if ready:
                self._failures = 0
                self._ok_until = now + self.success_ttl
                return True
            delay = self.failure_ttl[min(self._failures, len(self.failure_ttl) - 1)]
            self._failures += 1
            self._fail_until = now + delay
            return False


class ReadinessGate:
    exempt = frozenset({"/health", "/ready", "/style.css", "/resume.css", "/print.js", "/career.js"})

    def __init__(self, app, readiness):
        self.app = app
        self.readiness = readiness

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] not in self.exempt:
            if not await self.readiness.ensure():
                response = JSONResponse({"status": "unavailable"}, status_code=503,
                                        headers={"Cache-Control": "no-store", "Retry-After": "5"})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(settings=None, sessions=None, identity=None, billing=None):
    from urllib.parse import urlsplit

    config = settings or Settings.from_env()
    configure_logging()
    hostname = urlsplit(config.origin).hostname
    owns_engine = sessions is None
    if sessions is None:
        sessions = database(config.db_url, schema_mode=config.schema_mode,
                            pool_size=config.db_pool_size, max_overflow=config.db_max_overflow,
                            pool_timeout=config.db_pool_timeout, connect_timeout=config.db_connect_timeout)
    engine = sessions.kw.get("bind") if owns_engine else None
    sessions.configure(info={"owner_id": config.owner_id, "public_access": config.public_google or config.public_signup})

    def schema_probe():
        if engine is not None:
            return schema_ready(engine)
        try:
            with sessions() as db:
                return verify_shape(db.connection())
        except (SQLAlchemyError, OSError):
            return False

    readiness = Readiness(lambda: run_in_threadpool(schema_probe))
    identity = identity or SupabaseIdentity(config)
    billing = (billing or StripeBilling(config)) if config.billing_enabled else None
    connector = WorkspaceOAuth(sessions, config)
    # Render generates standard Base64. Fernet expects the URL-safe alphabet.
    seal = Fernet(config.cookie_key.replace("+", "-").replace("/", "_").encode())
    secure = config.origin.startswith("https:")
    cookie = "__Host-pursuit" if secure else "pursuit-local"
    mcp = FastMCP("Pursuit Kit", instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
                  max_request_body_size=200_000,
                  auth_server_provider=connector,
                  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                      allowed_hosts=[urlsplit(config.origin).netloc], allowed_origins=[config.origin]),
                  auth=AuthSettings(issuer_url=config.origin, resource_server_url=connector.resource,
                      validate_token_resource=True, required_scopes=[SCOPE],
                      client_registration_options=ClientRegistrationOptions(
                          enabled=True, valid_scopes=SCOPES, default_scopes=SCOPES),
                      revocation_options=RevocationOptions(enabled=True)))

    def mcp_identity():
        token = get_access_token()
        if not token or not token.subject:
            raise ValueError("Connect your Pursuit Kit account first.")
        client = connector.client_name(token.client_id)
        if not client:
            raise UserError("Reconnect this client.")
        return token.subject, client

    def career_action(owner, payload, connected=False):
        with sessions.begin() as db:
            account = workspace(db, owner, locked=True, paid=connected)
            saved = account.profile
            if connected and not saved.get("allowCareerTools"):
                raise UserError("Enable career editing for connected apps in Career profile first.")
            notes, state = saved.get("career", ""), saved.get("review", {})
            if payload.get("action") != "review":
                state = career.change(notes, state, payload)
                account.profile = {**saved, "review": state}
            view, combined = career.review(notes, state)
            view["preview"] = combined
            return view

    def submit(owner, job, label, bullets, route):
        run = save_draft(sessions, owner, job, label, bullets, route)
        return preview(run, f"{config.origin}/runs/{run['id']}")

    def workspace_url(owner):
        with sessions() as db:
            workspace(db, owner, paid=True)
        return config.origin + "/"

    register_tools(mcp, mcp_identity, lambda owner, payload: career_action(owner, payload, True),
                   lambda owner, job: prepare(sessions, owner, job), submit, workspace_url)

    def resume_identity():
        owner, client = mcp_identity()
        if not get_access_token().token.startswith("manage."):
            raise UserError("Reconnect Pursuit Kit to allow review, editing, approval and downloads.")
        return owner, client

    def revise(owner, run_id, revision, edits, discard, approve, **options):
        run = update_draft(sessions, owner, run_id, str(revision), edits, discard, approve, **options)
        if not run:
            raise UserError("Resume not found.")
        return resume_view(run)

    def share(run_id, revision, fmt):
        return download_link(sessions, seal, config.origin, get_access_token(), run_id, revision, fmt)

    register_resume_tools(mcp, resume_identity,
                          lambda owner, run_id, offset, include: review_saved(sessions, owner, run_id, offset, include),
                          revise, share, lambda owner, rid, rev, clear: set_baseline(sessions, owner, rid, rev, clear))

    async def download(request):
        result = await run_in_threadpool(download_file, sessions, seal, config.client_for,
                                         request.path_params["ticket"])
        if result is None:
            raise HTTPException(404, "Download unavailable. Request a fresh link in your connected app.")
        fmt, content = result
        return Response(content, media_type=MIME[fmt],
                        headers={"Content-Disposition": f'attachment; filename="resume.{fmt}"',
                                 "X-Robots-Tag": "noindex, nofollow"})

    def page(title, body, status=200, *, compact=False):
        layout = "shell access" if compact else "shell"
        footer = ('<footer class="shell"><p><a href="/privacy">Privacy policy</a></p></footer>'
                  if config.public_google else "")
        return HTMLResponse(
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} | Pursuit Kit</title><link rel="stylesheet" href="/style.css">'
            '<header class="topbar"><div class="shell"><a class="brand" href="/">Pursuit Kit</a></div></header>'
            f'<main class="{layout}"><h1>{escape(title)}</h1>{body}</main>{footer}</html>', status_code=status,
        )

    def access(title, body):
        return page(title, body, compact=True)

    def read_cookie(request):
        try:
            return json.loads(seal.decrypt(request.cookies.get(cookie, "").encode(), ttl=3600))
        except (InvalidToken, ValueError):
            return {}

    def write_cookie(response, values):
        response.set_cookie(cookie, seal.encrypt(json.dumps(values).encode()).decode(), max_age=3600,
                            secure=secure, httponly=True, samesite="lax", path="/")
        return response

    def form(action, csrf, fields, button):
        return (f'<form method="post" action="{escape(action)}">'
                f'<input name="csrf" type="hidden" value="{escape(csrf)}">{fields}'
                f'<button type="submit">{escape(button)}</button></form>')

    async def fields(request):
        if request.headers.get("origin") not in (None, config.origin):
            raise HTTPException(403, "Open this form on the Pursuit Kit website.")
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            raise HTTPException(400, "The form size is invalid.") from None
        if not 0 < length <= 256_000:
            raise HTTPException(413, "The form is empty or too large.")
        data = await request.form(max_fields=70, max_part_size=256_000)
        token = data.get("csrf", "")
        expected = read_cookie(request).get("csrf", "")
        if not expected or not isinstance(token, str) or not token.isascii() or not compare_digest(token, expected):
            raise HTTPException(403, "Refresh this page and try again.")
        return data

    def checked_owner(claims):
        owner = str(UUID(claims["sub"]))
        if config.owner_id:
            with sessions() as db:
                allowed = private_owner(db, config.owner_id)
            if owner != allowed or not config.owner_email or (claims.get("email") or "").lower() != config.owner_email:
                raise HTTPException(403, "This workspace is private.")
        return owner

    async def subject(request, fail=True):
        session = read_cookie(request)
        if session.get("stage") == ("google_signed_in" if config.public_google else "signed_in"):
            try:
                claims = await run_in_threadpool(identity.claims, session["token"], not config.public_google)
                return checked_owner(claims)
            except (IdentityError, KeyError, ValueError):
                pass
        if fail:
            raise HTTPException(401, "Sign in with Google to continue." if config.public_google else "Sign in with your authenticator to continue.")
        return None

    def pending_client(handle):
        if not handle:
            return None
        client = connector.pending(handle) if len(handle) < 100 else None
        if not client:
            raise HTTPException(400, "This connection expired. Start again from your AI client.")
        return client

    def connect_query(handle):
        return "?" + urlencode({"connect": handle}) if handle else ""

    async def home(request):
        owner = await subject(request, fail=False)
        if not owner:
            signup = ('<a class="button secondary" href="/sign-up">Create account</a>'
                      if config.signup_enabled else "")
            actions = '<a class="button" href="/sign-in">Sign in</a>' + signup
            if config.public_google:
                actions = ('<a class="button" href="/connect">Connect your AI client</a>'
                           '<a class="button secondary" href="/sign-in">Continue with Google</a>'
                           '<p>Free signup. Your first sign-in creates your own private workspace.</p>')
            start = ""
            if config.signup_enabled:
                auth_host = urlsplit(config.supabase_url).hostname
                start = f"""<h3>Start in Codex or Claude Code</h3>
                    <p>On macOS with the desktop harness installed, ask your AI assistant</p>
                    <blockquote>Use pursuit-kit-harness to start onboarding.</blockquote>
                    <p><a class="button" href="https://github.com/KshitijV97/pursuit-kit/blob/main/docs/desktop-onboarding.md#install">Install the Mac harness</a></p>
                    <details><summary>Mac setup details</summary>
                      <p>Save these lines in <code>.pursuit-kit/harness.env</code> during installation.</p>
                      <code>PURSUIT_ORIGIN={escape(config.origin)}<br>PURSUIT_AUTH=https://{escape(auth_host)}</code>
                    </details>
                    <p>Or <a href="https://github.com/KshitijV97/pursuit-kit/blob/main/docs/ai-clients.md#private-workspace">connect your AI client</a> to <code>{escape(connector.resource)}</code> and create your account during authorization.</p>"""
            return page("Pursuit Kit", """
                <section class="welcome">
                  <div><span class="kicker">Career workspace</span>
                    <h2>One career.<br>Many resumes.</h2>
                    <p>Bring your notes, LinkedIn excerpts and past resumes together.
                    Draft in your AI chat, then review the source behind each bullet.</p>
                    """ + start + """<div class="actions">""" + actions + """</div>
                  </div>
                  <div class="folio" aria-hidden="true">
                    <div class="sheet"><b>Experience</b><i></i><i></i><i></i>
                      <b>Projects</b><i></i><i></i></div>
                    <span>✓ &nbsp; Source linked</span>
                  </div>
                </section>""")
        csrf = read_cookie(request)["csrf"]
        with sessions() as db:
            account = workspace(db, owner)
            if not billing and not account.profile.get("career") and not account.profile.get("name") and not request.query_params.get("skip"):
                return page("Welcome to Pursuit Kit", """
                    <section class="panel"><h2>1. Start with your career notes</h2>
                    <p>Open your profile, enter your contact details and replace the sample notes. Save your profile before comparing sources.</p>
                    <a class="button" href="/profile#details">Set up my profile</a></section>
                    <section class="panel"><h2>2. Compare your sources</h2>
                    <p>Choose <strong>Add a source</strong> for each role. Paste excerpts from your previous resume and LinkedIn.
                    Review conflicting dates, titles and results, then save your decisions.</p>
                    <a href="/profile#studio">Open career library</a></section>
                    <section class="panel"><h2>3. Work in your AI chat</h2>
                    <p>Enable connected apps in your profile when ready to share your notes. Your chat service runs the AI.</p>
                    <p>MCP connector URL <code>""" + escape(connector.resource) + """</code></p>
                    <a href="/?skip=1">Go to workspace</a></section>""" + form("/sign-out", csrf, "", "Sign out"))
            items = db.scalars(select(Run).where(Run.owner == owner).limit(100)).all()
            # Only each owner's own resume metadata reaches this page.
            history = "".join(f'<li><a href="/runs/{item.id}">{escape(item.document["label"])}</a>'
                              f' <span class="badge">{"Approved" if item.document["approved"] else "Draft"}</span></li>'
                              for item in reversed(items))
            paid = account.paid
            has_billing = bool(account.stripe_customer)
        billing_forms = ""
        if has_billing and billing:
            billing_forms += form("/billing/portal", csrf, "", "Manage test subscription")
        if not paid:
            billing_forms += form("/billing/checkout", csrf, "", "Start CA$15/month test subscription")
        if billing and request.query_params.get("billing") == "processing" and not paid:
            billing_forms += '<p>Waiting for Stripe to confirm payment. Refresh this page in a moment.</p>'
        connections = "".join(form("/connect/disconnect", csrf,
            f'<input type="hidden" name="client" value="{escape(identifier)}">', "Disconnect " + name)
            for identifier, name in connector.connections(owner).items())
        return page("Your workspace", ('<p>Private workspace</p>' if not billing else '<p>Stripe test mode. No real charges.</p>') + billing_forms
                    + ('<p>Paid test access is active.</p>' if paid and billing else '')
                    + '<div class="dashboard"><section class="panel"><h2>Resume history</h2>'
                    + '<ul class="records">' + (history or '<li>Draft a resume in your AI chat to see it here.</li>') + '</ul></section>'
                    + '<aside class="panel"><h2>Career profile</h2><p>Update your notes and review conflicting sources.</p>'
                    + '<a class="button" href="/profile">Career profile</a></aside></div>'
                    + '<section class="panel"><h2>Connected apps</h2>'
                    + ('<a href="/connect">Connect another AI client</a>' if config.public_google else '')
                    + (f'<p>MCP connector URL <code>{escape(connector.resource)}</code></p>'
                       + '<details><summary>Available callbacks</summary><p>' + escape(", ".join(config.callbacks.values())) + '</p></details>'
                       + '<p>Your chat handles AI work. Enable career editing in Career profile to compare sources.</p>'
                       if paid else "") + connections
                    + '</section>'
                    + '<p><a href="/account/data">Download workspace data</a></p>'
                    + form("/sign-out", csrf, "", "Sign out"))

    def sign_in_form(csrf, handle, email="", error=None, combined=False):
        client = pending_client(handle)
        if config.public_google:
            return access(f"Connect {client}" if client else "Sign in to Pursuit Kit",
                          '<p>Sign in or create a free, private workspace with your Google account.</p>'
                          '<p>We use your verified email and Google identity to find your workspace. '
                          '<a href="/privacy">How we use your information</a></p>'
                          '<a class="button" href="/auth/google">Continue with Google</a>')
        google = ('<a class="button secondary" href="/auth/google">Continue with Google</a>'
                  '<p class="divider">or use email</p>' if config.google_login else "")
        links = ""
        if config.recovery_email:
            links = f'<p><a href="/reset-password{connect_query(handle)}">Forgot password?</a></p>'
            if config.owner_id and config.owner_id != "signup":
                links += f'<p>First visit? <a href="/activate{connect_query(handle)}">Set up your password</a></p>'
        if config.signup_enabled:
            links += f'<p>First visit? <a href="/sign-up{connect_query(handle)}">Create your account</a></p>'
        intro = '<p>Use the email reserved for your private workspace.</p>' if config.owner_id else ""
        title = f"Connect {client}" if client else "Sign in"
        notice = f'<p role="alert">{escape(str(error))}</p>' if error else ""
        body = (intro + google + notice + form("/sign-in", csrf,
            f'<label>Email<input type="email" name="email" value="{escape(email)}" required autocomplete="username"></label>'
            '<label>Password<input type="password" name="password" required autocomplete="current-password"></label>',
            "Sign in with email") + links)
        if combined and config.signup_enabled and not config.owner_id:
            body += ('<section aria-labelledby="create-account-title">'
                     '<h2 id="create-account-title">New here? Create your account</h2>'
                     '<p>Confirm your email, set up an authenticator app, then approve this connection. '
                     'You can add or review your career profile during approval.</p>'
                     + form("/sign-up", csrf,
                            f'<label>Email<input type="email" name="email" value="{escape(email)}" '
                            'required autocomplete="username"></label>'
                            f'<label>Password<input type="password" name="password" minlength="{MIN_LENGTH}" '
                            f'maxlength="{MAX_LENGTH}" required autocomplete="new-password"></label>',
                            "Create account") + '</section>')
        return page(title, body, 400 if error else 200, compact=True)

    def begin_sign_in(handle="", *, combined=False):
        if handle:
            pending_client(handle)
        csrf = token_urlsafe(24)
        return write_cookie(sign_in_form(csrf, handle, combined=combined),
                            {"csrf": csrf, "handle": handle})

    async def sign_in(request):
        state = read_cookie(request)
        if request.method == "GET":
            handle = request.query_params.get("connect", "")
            return begin_sign_in(handle)
        data = await fields(request)
        password = data.get("password", "")
        text(password, 1024, "Password")
        email = text(data.get("email", ""), 254, "Email").lower()
        if config.owner_id and email != config.owner_email:
            raise HTTPException(403, "This workspace is private.")
        try:
            token = await run_in_threadpool(identity.sign_in, email, password)
        except AuthRequestError as exc:
            kept = {"csrf": state.get("csrf") or token_urlsafe(24), "handle": state.get("handle", "")}
            return write_cookie(sign_in_form(kept["csrf"], kept["handle"], email, exc), kept)
        checked_owner(await run_in_threadpool(identity.claims, token, False))
        return write_cookie(RedirectResponse("/authenticator", 303),
                            {"csrf": token_urlsafe(24), "stage": "challenge", "token": token,
                             "handle": state.get("handle", "")})

    def pkce():
        verifier = token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        return verifier, {"code_challenge": challenge, "code_challenge_method": "s256"}

    async def exchange_provider_code(code, verifier):
        if not verifier or not code or len(code) > 2048:
            raise IdentityError("Invalid callback")
        result = await run_in_threadpool(identity.call, "POST", "/token?grant_type=pkce",
                                         {"auth_code": code, "code_verifier": verifier})
        if not isinstance(result, dict) or not result.get("access_token"):
            raise IdentityError("Invalid callback")
        return result["access_token"]

    async def google_login(request):
        if not (config.google_login or config.public_google):
            raise HTTPException(404)
        verifier, params = pkce()
        params.update(provider="google", redirect_to=config.origin + "/auth/google/callback")
        url = config.supabase_url + "/auth/v1/authorize?" + urlencode(params)
        return write_cookie(RedirectResponse(url, 303),
                            {"flow": "google", "verifier": verifier, "handle": read_cookie(request).get("handle", "")})

    async def authenticator(request):
        state = read_cookie(request)
        if state.get("stage") not in ("challenge", "recovery_challenge"):
            raise HTTPException(401, "Sign in again to continue.")
        token, csrf = state["token"], state["csrf"]
        factors = await run_in_threadpool(identity.factors, token)
        verified = {factor["id"] for factor in factors
                    if factor["status"] == "verified" and factor["factor_type"] == "totp"}
        recovery = state["stage"] == "recovery_challenge"
        code_field = '<label>Authenticator code<input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" required></label>'
        if request.method == "GET":
            if verified:
                options = "".join(f'<option value="{escape(v)}">Authenticator {i}</option>'
                                  for i, v in enumerate(sorted(verified), 1))
                return access("Verify your authenticator", form("/authenticator", csrf,
                    '<label>Authenticator<select name="factor">' + options + '</select></label>' + code_field, "Verify"))
            if recovery and not config.owner_id:
                raise HTTPException(403, "Contact the pilot owner to recover an account without an enrolled authenticator.")
            return access("Set up an authenticator", '<p>Use an authenticator app on your phone to scan the setup code. Enter its six-digit code to finish. You’ll need this app for sign-in and password recovery.</p>'
                        + form("/authenticator", csrf, '<input name="enroll" type="hidden" value="yes">', "Show setup code"))
        data = await fields(request)
        if data.get("enroll") == "yes" and not verified and (not recovery or config.owner_id):
            factor = await run_in_threadpool(identity.enroll, token)
            review = form("/authenticator", csrf, f'<input name="factor" type="hidden" value="{escape(factor["id"])}">'
                          + code_field, "Verify and finish")
            secret = escape(factor["totp"]["secret"])
            svg = factor["totp"].get("qr_code", "")
            svg = svg.removeprefix("data:image/svg+xml;utf-8,")
            image = ""
            if svg.lstrip().startswith("<svg") and len(svg) < 150_000:
                encoded = base64.b64encode(svg.encode()).decode()
                image = (f'<p><img width="200" height="200" src="data:image/svg+xml;base64,{encoded}" '
                         'alt="Pursuit Kit authenticator setup QR code"></p>')
            return write_cookie(access("Set up an authenticator", image
                + f'<p>Scan the code or enter this key in your authenticator app.</p><p><code>{secret}</code></p>'
                + review), {**state, "enrollment": factor["id"]})
        try:
            factor = str(UUID(data.get("factor", "")))
        except ValueError:
            raise HTTPException(400, "Choose a valid authenticator.") from None
        code = data.get("code", "")
        if (factor not in verified and (verified or factor != state.get("enrollment"))) or not code.isascii() or not code.isdigit() or len(code) != 6:
            raise HTTPException(400, "Enter a six-digit code for your selected authenticator.")
        upgraded = await run_in_threadpool(identity.verify, token, factor, code)
        claims = await run_in_threadpool(identity.claims, upgraded)
        owner = checked_owner(claims)
        if recovery:
            return write_cookie(RedirectResponse("/reset-password/finish", 303),
                                {"csrf": token_urlsafe(24), "stage": "recovery_verified", "token": upgraded,
                                 "handle": state.get("handle", "")})
        return finish_login(owner, upgraded, state)

    def finish_login(owner, token, state):
        try:
            with sessions.begin() as db:
                if not db.get(Account, owner):
                    db.add(Account(id=owner))
        except IntegrityError:
            # A parallel verified sign-in may have created this same account.
            with sessions() as db:
                if not db.get(Account, owner):
                    raise
        handle = state.get("handle")
        if handle and not connector.pending(handle):
            response = access("Connection expired",
                '<p>You’re signed in, but this connection request expired. '
                'Return to your AI client and start a fresh authorization. '
                'You do not need to create your account again.</p>'
                '<p><a class="button" href="/">Open your workspace</a></p>')
        else:
            response = RedirectResponse("/connect/client?request=" + quote(handle) if handle else "/", 303)
        return write_cookie(response,
                            {"csrf": token_urlsafe(24), "token": token,
                             "stage": "google_signed_in" if config.public_google else "signed_in"})

    async def sign_out(request):
        await fields(request)
        state = read_cookie(request)
        if state.get("stage") in ("signed_in", "google_signed_in"):
            try:
                await run_in_threadpool(identity.call, "POST", "/logout?scope=local", None, state["token"])
            except IdentityError:
                pass
        response = RedirectResponse("/", 303)
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite="lax", path="/")
        return response

    def password_form(csrf, *, email=None, error=None, handle=""):
        signup = email is not None
        title = "Create your account" if signup else "Choose a new password"
        hint = ("Use an email address you can verify." if signup else
                "Sign in again after saving. Connected apps will be disconnected.")
        inputs = (f'<label>Email<input type="email" name="email" autocomplete="username" '
                  f'value="{escape(email)}" required></label>' if signup else "")
        invalid = ' aria-invalid="true" aria-describedby="password-error"' if error else ""
        inputs += (f'<label>{"Password" if signup else "New password"}'
                   f'<input type="password" name="password" minlength="{MIN_LENGTH}" maxlength="{MAX_LENGTH}" '
                   f'autocomplete="new-password" required{invalid}></label>')
        if error:
            inputs += f'<p id="password-error" role="alert">{escape(str(error))}</p>'
        body = (f'<p>{hint} Use {MIN_LENGTH}–{MAX_LENGTH:,} characters.</p>'
                + form("/sign-up" if signup else "/reset-password/finish", csrf, inputs,
                       "Create account" if signup else "Save new password"))
        if signup:
            body += f'<a href="/sign-in{connect_query(handle)}">Already registered? Sign in</a>'
        response = page(title, body, 400 if error else 200, compact=True)
        if isinstance(error, PasswordRejected):
            response.headers["Pursuit-Password-Error"] = error.code
        return response

    async def sign_up(request):
        if not config.signup_enabled:
            raise HTTPException(404)
        if request.method == "GET":
            handle = request.query_params.get("connect", "")
            pending_client(handle)
            csrf = token_urlsafe(24)
            return write_cookie(password_form(csrf, email="", handle=handle), {"csrf": csrf, "handle": handle})
        data = await fields(request)
        handle = read_cookie(request).get("handle", "")
        client = pending_client(handle)
        email = text(data.get("email", ""), 254, "Email").lower()
        password = data.get("password", "")
        if error := password_error(password):
            return password_form(data["csrf"], email=email, error=error, handle=handle)
        verifier, params = pkce()
        if config.public_signup or email == config.owner_email:
            target = quote(config.origin + "/sign-up/confirmed", safe="")
            try:
                await run_in_threadpool(identity.call, "POST", "/signup?redirect_to=" + target,
                                        {"email": email, "password": password, **params})
            except PasswordRejected as exc:
                return password_form(data["csrf"], email=email, error=exc, handle=handle)
            except IdentityError:
                return page("Signup unavailable",
                    '<p>Registration could not be completed. Check your password or try later. '
                    'If you already registered, sign in or reset your password.</p>'
                    f'<a href="/sign-up{connect_query(handle)}">Try again</a> · '
                    f'<a href="/sign-in{connect_query(handle)}">Sign in</a>', 400, compact=True)
        if client:
            return write_cookie(access("Confirm your email",
                f'<p>Open the latest confirmation link in this browser to continue connecting {escape(client)}. '
                'You’ll verify your authenticator and review access next.</p>'
                f'<p>Confirmed on another device? <a href="/sign-in{connect_query(handle)}">Sign in here</a>.</p>'),
                {"flow": "signup", "verifier": verifier, "handle": handle})
        return write_cookie(access("Confirm your email",
            '<p>Check your inbox for a confirmation link. Open it in any browser, then sign in '
            'with your password to set up your authenticator.</p><a href="/sign-in">Sign in</a>'), {})

    async def confirmed(request):
        if not config.signup_enabled:
            raise HTTPException(404)
        state = read_cookie(request)
        code = request.query_params.get("code", "")
        if state.get("flow") == "signup":
            handle = state["handle"]
            pending_client(handle)
            try:
                token = await exchange_provider_code(code, state.get("verifier"))
                checked_owner(await run_in_threadpool(identity.claims, token, False))
            except (IdentityError, KeyError):
                return page("Check your confirmation link",
                    '<p>Use the newest email in the browser that started signup.</p>'
                    f'<a href="/sign-in{connect_query(handle)}">Already confirmed? Sign in</a>', 400, compact=True)
            return write_cookie(RedirectResponse("/authenticator", 303),
                {"csrf": token_urlsafe(24), "stage": "challenge", "token": token, "handle": handle})
        if not code:
            return page("Check your confirmation link", '<a href="/sign-up">Return to signup</a>', 400, compact=True)
        return RedirectResponse("/sign-in", 303)

    async def reset_password(request):
        if config.signup_enabled and request.url.path == "/activate":
            return RedirectResponse("/sign-up", 303)
        if not config.recovery_email:
            raise HTTPException(404, "Password reset email is disabled for this pilot.")
        setup = request.url.path == "/activate"
        if setup and not config.owner_id:
            raise HTTPException(404)
        state = read_cookie(request)
        if request.method == "GET":
            handle = request.query_params.get("connect", "") or state.get("handle", "")
            if handle:
                pending_client(handle)
            csrf = token_urlsafe(24)
            title = "Set up your password" if setup else "Reset password"
            where = "any browser" if config.owner_id else "this same browser"
            return write_cookie(access(title,
                f'<p>Enter your workspace email. Open the latest link in {where}, then verify with an authenticator app.</p>'
                + form(request.url.path, csrf, '<label>Email<input name="email" type="email" required autocomplete="email"></label>',
                       "Send setup link" if setup else "Send reset link")
                + f'<a href="/sign-in{connect_query(handle)}">Back to sign in</a>'),
                {"csrf": csrf, "handle": handle})
        handle = state.get("handle", "")
        data = await fields(request)
        email = text(data.get("email", ""), 254, "Email").strip().lower()
        verifier, params = pkce()
        callback = config.origin + "/reset-password/callback"
        if config.owner_id:
            # Bind the verifier to this private deployment. The provider still requires
            # its matching one-time code and the app independently requires MFA.
            payload = json.dumps({"recovery": verifier, "owner": config.owner_id, "handle": handle}).encode()
            callback += "/" + seal.encrypt(payload).decode().rstrip("=")
        redirect = quote(callback, safe="")
        if not config.owner_id or email == config.owner_email:
            try:
                await run_in_threadpool(identity.call, "POST", "/recover?redirect_to=" + redirect,
                                        {"email": email, **params})
            except IdentityError:
                # Avoid disclosing which addresses are registered.
                pass
        where = "any browser" if config.owner_id else "this browser"
        return write_cookie(access("Check your email",
            f"<p>If a reset link can be sent, open the latest link in {where}.</p>"
            "<p>Check spam and confirm you used your workspace email. Delivery limits apply.</p>"),
            {} if config.owner_id else {"flow": "recovery", "verifier": verifier, "handle": handle})

    async def auth_callback(request):
        state = read_cookie(request)
        google = request.url.path == "/auth/google/callback"
        enabled = (config.public_google or config.google_login) if google else config.recovery_email
        code = request.query_params.get("code", "")
        if not enabled:
            raise HTTPException(404)
        if not google and config.owner_id:
            ticket = request.path_params.get("ticket", "")
            try:
                if not ticket or len(ticket) > 1024:
                    raise InvalidToken
                payload = json.loads(seal.decrypt((ticket + "=" * (-len(ticket) % 4)).encode(), ttl=3600))
                if payload.get("owner") != config.owner_id:
                    raise InvalidToken
                state = {"flow": "recovery", "verifier": payload["recovery"],
                         "handle": payload.get("handle", "")}
            except (InvalidToken, ValueError, KeyError):
                state = {}
        try:
            if state.get("flow") != ("google" if google else "recovery"):
                raise IdentityError("Invalid callback")
            token = await exchange_provider_code(code, state.get("verifier"))
        except IdentityError:
            if google:
                raise HTTPException(400, "Start Google sign-in again in this browser.") from None
            return page("This link is no longer valid",
                '<p>Use your most recent password email. Each link works once.</p>'
                '<a class="button" href="/reset-password">Request a new link</a>', 400, compact=True)
        claims = await run_in_threadpool(identity.claims, token, False)
        owner = checked_owner(claims)
        if config.public_google and google:
            await run_in_threadpool(verify_google_session, identity, token, claims)
            return finish_login(owner, token, state)
        return write_cookie(RedirectResponse("/authenticator", 303),
                            {"csrf": token_urlsafe(24), "stage": "challenge" if google else "recovery_challenge",
                             "token": token, "handle": state.get("handle", "")})

    async def recovery_finish(request):
        state = read_cookie(request)
        if state.get("stage") != "recovery_verified":
            raise HTTPException(403, "Open a recovery link and verify your authenticator first.")
        claims = await run_in_threadpool(identity.claims, state["token"])
        checked_owner(claims)
        if request.method == "GET":
            return password_form(state["csrf"])
        data = await fields(request)
        password = data.get("password", "")
        if error := password_error(password):
            return password_form(state["csrf"], error=error)
        try:
            await run_in_threadpool(identity.call, "PUT", "/user", {"password": password}, state["token"])
        except PasswordRejected as exc:
            return password_form(state["csrf"], error=exc)
        await run_in_threadpool(connector.disconnect, str(UUID(claims["sub"])))
        await run_in_threadpool(identity.call, "POST", "/logout?scope=global", None, state["token"])
        handle = state.get("handle", "")
        target = "/sign-in" + connect_query(handle) if handle and connector.pending(handle) else "/sign-in"
        return write_cookie(RedirectResponse(target, 303), {})

    def profile_version(profile):
        # Library edits use their own revision and do not overwrite this form.
        return career.digest({k: v for k, v in profile.items() if k != "review"})

    async def profile(request):
        owner = await subject(request)
        csrf = read_cookie(request)["csrf"]
        if request.method == "POST":
            values = await fields(request)
            updated = {key: text(values.get(key, ""), 250, key.capitalize()) for key in PROFILE_FIELDS}
            for key in ("linkedin", "portfolio", "github"):
                safe_link(updated[key])
            updated["career"] = text(values.get("career", ""), 90000, "Career notes")
            with sessions.begin() as db:
                account = workspace(db, owner, locked=True)
                if account.profile and values.get("version") != profile_version(account.profile):
                    raise UserError("Your profile changed. Reopen the profile before saving.")
                account.profile = {**account.profile, **updated, "allowCareerTools": values.get("tools") == "yes"}
            return RedirectResponse("/", 303)
        with sessions() as db:
            saved = workspace(db, owner).profile
        inputs = "".join(f'<label>{key.title()}<input name="{key}" value="{escape(saved.get(key, ""))}"></label>'
                         for key in PROFILE_FIELDS)
        inputs += f'<label>Career notes (Markdown)<textarea name="career" rows="18">{escape(saved.get("career", CAREER_TEMPLATE))}</textarea></label>'
        enabled = " checked" if saved.get("allowCareerTools") else ""
        inputs += (f'<input type="hidden" name="version" value="{profile_version(saved)}">'
                   '<div class="career-access">'
                   f'<label><input type="checkbox" name="tools" value="yes" aria-describedby="access-help"{enabled}> '
                   'Allow connected apps to read career notes and source excerpts, import facts and save decisions</label>'
                   '<button type="button" class="secondary" aria-describedby="access-help">Why allow this?</button>'
                   f'<span role="tooltip" id="access-help">{escape(CAREER_ACCESS_HELP)}</span></div>')
        panel = (ROOT / "static" / "career.html").read_text()
        return page("Career profile", panel + '<section class="panel" id="details"><h2>Resume details</h2>'
                    + form("/profile", csrf, inputs, "Save profile") + "</section>")

    async def career_request(request):
        owner = await subject(request)
        data = await fields(request)
        try:
            payload = dict(data)
            payload["skip"] = payload.get("skip") == "true"
            return JSONResponse(await run_in_threadpool(career_action, owner, payload))
        except career.ReviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def subscribe(request):
        owner = await subject(request)
        await fields(request)
        url = await run_in_threadpool(billing.checkout, sessions, owner)
        return RedirectResponse(url, 303)

    async def portal(request):
        owner = await subject(request)
        await fields(request)
        with sessions() as db:
            customer = workspace(db, owner).stripe_customer
        if not customer:
            raise HTTPException(400, "Start a subscription to open billing settings.")
        return RedirectResponse(await run_in_threadpool(billing.portal_url, customer), 303)

    async def stripe_webhook(request):
        raw = await request.body()
        if len(raw) > 1_000_000:
            raise HTTPException(413, "The webhook is too large.")
        try:
            await run_in_threadpool(billing.record, sessions, raw, request.headers.get("stripe-signature", ""))
        except BillingError as exc:
            if "signature" in str(exc):
                return Response("Invalid webhook", status_code=400)
            return Response("Try delivery again", status_code=503)
        return Response(status_code=204)

    async def plugin(request):
        client = request.path_params["client"]
        content = plugin_archive(config.origin, client)
        if not content:
            raise HTTPException(404)
        return Response(content, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="pursuit-kit-{client}.zip"'})

    async def privacy(request):
        address = os.environ.get("PUBLIC_SUPPORT_EMAIL", "").strip()
        contact = (f'<a href="mailto:{escape(address)}">{escape(address)}</a>' if address else
                   "the support email shown in the Google sign-in consent screen")
        policy = (ROOT / "static" / "privacy.html").read_text()
        return page("Pursuit Kit privacy policy", policy.replace("{support}", contact))

    async def connect_guide(request):
        guide = (ROOT / "static" / "connect.html").read_text()
        gemini = ("Open Connected Apps, choose Add a custom app and enter the server URL."
                  if config.gemini_redirect else "This server has no Gemini callback configured yet.")
        return page("Connect Pursuit Kit", guide.replace("{gemini}", gemini).replace("{endpoint}", escape(connector.resource)))

    async def consent(request):
        owner = await subject(request, fail=False)
        if request.method == "GET":
            handle = request.query_params.get("request", "")
            callback = connector.pending_redirect(handle) if 0 < len(handle) < 100 else None
            client = config.client_for(callback or "")
            if not client:
                raise HTTPException(400, "This connection expired. Start again from your AI client.")
            if not owner:
                if config.inline_connect_login:
                    return begin_sign_in(handle, combined=config.signup_enabled)
                return RedirectResponse("/sign-in?connect=" + quote(handle), 303)
            csrf = read_cookie(request)["csrf"]
            hidden = f'<input type="hidden" name="request" value="{escape(handle)}">'
            with sessions() as db:
                account = workspace(db, owner)
                paid = account.paid
                public_profile = config.public_google or config.public_signup
                first = public_profile and not account.profile
                access = ("Career editing is enabled. This client can read notes and imported excerpts, "
                          "replace sources and save decisions." if account.profile.get("allowCareerTools")
                          else "Full career access is off. You can enable it in Career profile.")
            title = "Connect " + client
            if not paid:
                return page(title, '<p>Activate paid test access first, then return to this page.</p>'
                            '<p><a href="/" target="_blank" rel="noopener">Open billing</a></p>')
            if callback not in config.callbacks:
                # Limit the extra form-action origin to this registration's validated loopback port.
                request.scope["callback_origin"] = (" http://" + urlsplit(callback).netloc).encode()
            setup = ""
            if first:
                access = ""
                setup = ('<fieldset><legend>Start your career profile</legend>'
                           '<label>Resume name<input name="name" required maxlength="250" autocomplete="name"></label>'
                           '<label>Contact line (optional)<input name="contact" maxlength="250"></label>'
                           '<label><input type="checkbox" name="tools" value="yes"> Let connected apps read all career '
                           'notes and excerpts, import sources and save decisions</label>'
                           '<p>Enable this to import a resume in chat. You can also add notes on the website '
                           'and change this permission in Career profile.</p></fieldset>')
            return page(title, f'<p>{client} can read matched evidence, create and review resumes including contact details, '
                        f'edit and approve drafts, set a default resume and create download links. Anyone with a link can download '
                        f'that file for up to five minutes. {access}</p>'
                        f'<p>Only continue if you started this connection. Return address <code>{escape(callback)}</code></p>'
                        + form("/connect/client", csrf, hidden + setup + '<input type="hidden" name="manage" value="yes"><input type="hidden" name="allow" value="yes">', "Allow " + client)
                        + form("/connect/client", csrf, hidden, "Deny"))
        if not owner:
            raise HTTPException(401, "Sign in before connecting your client.")
        data = await fields(request)
        allow = data.get("allow") == "yes"
        profile = None
        if (config.public_google or config.public_signup) and allow and "name" in data:
            name = text(data["name"], 250, "Name")
            if not name:
                raise UserError("Enter a name for your resume.")
            profile = {"name": name, "contact": text(data.get("contact", ""), 250, "Contact"),
                       "career": "", "allowCareerTools": data.get("tools") == "yes"}
        target = await run_in_threadpool(connector.consent, data.get("request", ""), owner, allow,
                                         data.get("manage") == "yes", profile)
        return RedirectResponse(target, 303)

    async def disconnect(request):
        owner = await subject(request)
        data = await fields(request)
        await run_in_threadpool(connector.disconnect, owner, data.get("client"))
        return RedirectResponse("/", 303)

    def owned_run(owner, run_id):
        with sessions() as db:
            row = db.scalar(select(Run).where(Run.id == run_id, Run.owner == owner))
            if not row:
                raise HTTPException(404, "Resume not found.")
            return row.document

    async def review(request):
        owner = await subject(request)
        run_id = request.path_params["run_id"]
        run = owned_run(owner, run_id)
        if request.method == "POST":
            data = await fields(request)
            edits = []
            for index in range(len(run["bullets"])):
                removed = f"remove_{index}" in data
                edit = {"index": index, "removed": removed}
                if not removed and f"bullet_{index}" in data:
                    edit["text"] = data[f"bullet_{index}"]
                edits.append(edit)
            updated = await run_in_threadpool(update_draft, sessions, owner, run_id, data.get("revision"), edits,
                data.get("discard") == "yes", data.get("action") == "approve")
            if not updated:
                raise HTTPException(404, "Resume not found.")
            return RedirectResponse("/runs/" + run_id, 303)
        compute = run.get("compute", {})
        attribution = (f'<p>Drafted via {escape(compute["client"])} · No Pursuit Kit model calls. '
                       'See the client for usage.</p>' if compute else "")
        if run["approved"]:
            return page(run["label"], attribution + f'<p><a class="button" href="/print/{run_id}">Print / Save PDF</a> '
                        f'<a class="button secondary" href="/docx/{run_id}">Download Word (.docx)</a></p>')
        with sessions() as db:
            can_edit = workspace(db, owner).paid
        csrf = read_cookie(request)["csrf"]
        version = f'<input type="hidden" name="revision" value="{run["revision"]}">'
        content = ""
        for i, bullet in enumerate(run["bullets"]):
            wording = escape(bullet["text"])
            content += (f'<article><h2>{escape(bullet["section"])}</h2>'
                        f'<p>{escape(bullet["source"]["heading"])}</p>'
                        f'<p>{escape(bullet["source"]["evidence"])}</p>')
            if can_edit:
                checked = " checked" if bullet.get("removed") else ""
                content += (f'<label>Bullet {i + 1}<textarea name="bullet_{i}" rows="3" maxlength="420">{wording}</textarea></label>'
                            f'<label><input type="checkbox" name="remove_{i}"{checked}>Remove from resume</label>')
            else:
                content += f'<p>{wording}</p>'
            content += "</article>"
        if run["issues"]:
            content += "<h2>Flagged proposals</h2><ul>" + "".join(
                f'<li>{escape(issue.get("wording", ""))} {escape(issue.get("reason") or "Review these facts against your notes.")}</li>'
                for issue in run["issues"]) + "</ul>"
            if can_edit:
                content += '<label><input type="checkbox" name="discard" value="yes">Discard flagged proposals</label>'
        if can_edit:
            content = form("/runs/" + run_id, csrf, version + content, "Save edits")
            if not run["issues"]:
                content += form("/runs/" + run_id, csrf, version
                    + '<input type="hidden" name="action" value="approve">', "Approve saved draft")
        else:
            content += "<p>Renew paid access to edit or approve this draft.</p>"
        return page(run["label"], attribution + content)

    async def export(request):
        owner = await subject(request)
        run = owned_run(owner, request.path_params["run_id"])
        if not run["approved"]:
            raise HTTPException(409, "Approve the resume before exporting.")
        if request.url.path.startswith("/docx/"):
            content = await run_in_threadpool(resume_word, run)
            return Response(content, media_type=MIME["docx"],
                            headers={"Content-Disposition": 'attachment; filename="pursuit-kit-resume.docx"'})
        return HTMLResponse(resume_html(run))

    async def export_account(request):
        owner = await subject(request)
        with sessions() as db:
            profile_data = workspace(db, owner).profile
            documents = [row.document for row in db.scalars(select(Run).where(Run.owner == owner))]
        return Response(json.dumps({"profile": profile_data, "resumes": documents}, ensure_ascii=False),
                        media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="pursuit-kit-workspace.json"'})

    async def asset(request):
        name = request.url.path.rsplit("/", 1)[-1]
        if name not in {"style.css", "resume.css", "print.js", "career.js"}:
            raise HTTPException(404)
        return FileResponse(ROOT / "static" / name)

    async def errors(request, exc):
        status = exc.status_code if isinstance(exc, HTTPException) else 400
        return page("Could not continue", f'<p role="alert">{escape(str(exc.detail if isinstance(exc, HTTPException) else exc))}</p>'
                    '<p><a href="/">Return to your workspace</a></p>', status)

    # Cloud Run reserves some paths ending in "z", so do not use /healthz or /readyz.
    async def health(request):
        return JSONResponse({"status": "alive"}, headers={"Cache-Control": "no-store"})

    async def ready(request):
        ready = await readiness.ensure()
        headers = {"Cache-Control": "no-store"}
        if config.guide_origin:
            headers["Vary"] = "Origin"
            if request.headers.get("origin") == config.guide_origin:
                headers["Access-Control-Allow-Origin"] = config.guide_origin
                headers["Access-Control-Expose-Headers"] = "Retry-After"
        if ready:
            return JSONResponse({"status": "ready"}, headers=headers)
        return JSONResponse({"status": "unavailable"}, status_code=503,
                            headers={**headers, "Retry-After": "5"})

    mcp_app = mcp.streamable_http_app()
    # Some clients start OAuth discovery at the origin instead of the /mcp resource.
    discovery = "/.well-known/oauth-protected-resource"
    metadata = next(route for route in mcp_app.routes if route.path == discovery + "/mcp")
    mcp_app.routes.append(Route(discovery, metadata.endpoint, methods=metadata.methods))

    @asynccontextmanager
    async def lifespan(_app):
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            if owns_engine and engine is not None:
                await run_in_threadpool(engine.dispose)

    account_routes = [
        Route("/sign-in", sign_in), Route("/sign-up", sign_in), Route("/connect", connect_guide),
        Route("/privacy", privacy), Route("/plugins/{client}.zip", plugin),
    ] if config.public_google else [
        Route("/sign-in", sign_in, methods=["GET", "POST"]),
        Route("/authenticator", authenticator, methods=["GET", "POST"]),
        Route("/reset-password", reset_password, methods=["GET", "POST"]),
        Route("/sign-up", sign_up, methods=["GET", "POST"]),
        Route("/sign-up/confirmed", confirmed),
        Route("/reset-password/callback/{ticket}", auth_callback),
        Route("/activate", reset_password, methods=["GET", "POST"]),
        Route("/reset-password/callback", auth_callback),
        Route("/reset-password/finish", recovery_finish, methods=["GET", "POST"]),
    ]
    app = Starlette(routes=[
        Route("/", home), *account_routes,
        Route("/health", health), Route("/ready", ready),
        Route("/auth/google", google_login), Route("/auth/google/callback", auth_callback),
        Route("/sign-out", sign_out, methods=["POST"]),
        Route("/career.js", asset), Route("/career", career_request, methods=["POST"]),
        Route("/profile", profile, methods=["GET", "POST"]),
        *([Route("/billing/checkout", subscribe, methods=["POST"]), Route("/billing/portal", portal, methods=["POST"]),
           Route("/billing/webhook", stripe_webhook, methods=["POST"])] if billing else []),
        Route("/connect/client", consent, methods=["GET", "POST"]),
        Route("/connect/claude", consent, methods=["GET", "POST"]),
        Route("/connect/disconnect", disconnect, methods=["POST"]),
        Route("/runs/{run_id}", review, methods=["GET", "POST"]),
        Route("/download/{ticket}", download),
        Route("/print/{run_id}", export), Route("/docx/{run_id}", export),
        Route("/account/data", export_account),
        Route("/style.css", asset), Route("/resume.css", asset), Route("/print.js", asset),
        Mount("/", app=mcp_app),
    ], lifespan=lifespan, middleware=[Middleware(SecurityHeaders, callbacks=config.callbacks),
                Middleware(TrustedHostMiddleware, allowed_hosts=[hostname]),
                Middleware(ReadinessGate, readiness=readiness),
                Middleware(RequestEvents)],
       exception_handlers={HTTPException: errors, IdentityError: errors, UserError: errors, BillingError: errors})
    app.state.readiness = readiness
    app.state.engine = engine if owns_engine else None
    return app
