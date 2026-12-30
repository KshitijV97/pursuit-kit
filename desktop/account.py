"""Hosted account protocol. Credentials never cross the MCP tool boundary."""
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
import re
from secrets import token_urlsafe
from time import monotonic, time
from urllib.parse import parse_qs, urlsplit

from hosted.config import Settings
from hosted.passwords import REJECTIONS, password_error


class SetupError(Exception):
    """Only fixed, user-facing messages may be passed to this exception."""


INITIAL_CONNECT_BUDGET = 90.0
READY_REQUEST_LIMIT = 5.0
READY_RETRY_DELAYS = (1.0, 2.0, 4.0)


def wait_until_ready(http, cancelled, *, budget=None, clock=monotonic):
    """Wait for a cold workspace with one total budget across safe GET retries.

    Only GET /readyz is retried. Existing servers without the route are treated
    as unknown so older deployments keep working.
    """
    if budget is None:
        budget = INITIAL_CONNECT_BUDGET
    deadline = clock() + budget
    attempt = 0
    while not cancelled.is_set():
        remaining = deadline - clock()
        if remaining <= 0:
            return "timeout"
        response = None
        try:
            try:
                response = http.get("/readyz", timeout=min(remaining, READY_REQUEST_LIMIT))
            except TypeError:
                response = http.get("/readyz")
        except Exception:
            response = None
        if response is not None:
            status = response.status_code
            if status == 200:
                try:
                    data = response.json()
                except Exception:
                    data = None
                if (isinstance(data, dict) and set(data) == {"status"}
                        and data.get("status") == "ready"):
                    return "ready"
                return "unknown"
            if status not in (408, 429) and status < 500:
                return "unknown"
            retry_after = None
            try:
                raw = response.headers.get("retry-after", "")
                if raw:
                    retry_after = max(0.0, float(raw))
            except (AttributeError, TypeError, ValueError):
                retry_after = None
            delay = retry_after if retry_after is not None else READY_RETRY_DELAYS[
                min(attempt, len(READY_RETRY_DELAYS) - 1)]
        else:
            delay = READY_RETRY_DELAYS[min(attempt, len(READY_RETRY_DELAYS) - 1)]
        attempt += 1
        remaining = deadline - clock()
        if remaining <= 0:
            return "timeout"
        if cancelled.wait(min(max(delay, 0.05), remaining)):
            return "cancelled"
    return "cancelled"


class CredentialsRejected(SetupError):
    """The user can correct the form without restarting onboarding."""


def require(condition, message="Unexpected response from Pursuit Kit. Restart setup."):
    if not condition:
        raise SetupError(message)


@dataclass(frozen=True)
class Target:
    origin: str
    auth: str
    client: str
    port: int

    def __post_init__(self):
        require(self.client in ("Codex", "Claude Code"))
        require(1024 <= self.port <= 65535)
        require(re.fullmatch(r"https://[a-z0-9.-]+", self.origin))
        require(re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", self.auth))

    @property
    def callback(self):
        return (f"http://localhost:{self.port}/callback" if self.client == "Claude Code"
                else Settings.codex_callback(self.origin, self.port))


class Fields(HTMLParser):
    """Read only named controls from the matching first-party form."""
    def __init__(self, response, action):
        super().__init__()
        require(response.status_code == 200)
        self.action = action
        self.active = False
        self.values = {}
        self.factors = []
        self.secret = ""
        self.capture = None
        self.feed(response.text)
        require(self.values.get("csrf"))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.active = a.get("action") == self.action
        if tag == "code" and self.action == "/authenticator":
            self.capture = "secret"
        if not self.active:
            return
        if tag == "input" and a.get("name"):
            if a.get("type") != "checkbox" or "checked" in a:
                self.values[a["name"]] = a.get("value", "")
        if tag == "textarea" and a.get("name") == "career":
            self.capture = "career"
            self.values["career"] = ""
        if tag == "option" and a.get("value"):
            self.factors.append(a["value"])

    def handle_endtag(self, tag):
        if tag == "form":
            self.active = False
        if tag in ("code", "textarea"):
            self.capture = None

    def handle_data(self, data):
        if self.capture == "secret":
            self.secret += data
        elif self.capture == "career":
            self.values["career"] += data


def redirect(response, target):
    require(response.status_code in (302, 303) and response.headers.get("location") == target)


def token_data(response, client_id):
    require(response.status_code == 200, "The connection expired. Run setup and sign in again.")
    data = response.json()
    require(data.get("access_token") and data.get("refresh_token") and "resume" in data["scope"].split())
    return {"id": client_id, "access": data["access_token"], "refresh": data["refresh_token"],
            "expires": int(time()) + int(data["expires_in"])}


class AccountFlow:
    def __init__(self, http, target):
        self.http = http
        self.target = target

    def form(self, path):
        return Fields(self.http.get(path), path)

    def post(self, path, form, **values):
        return self.http.post(path, data={"csrf": form.values["csrf"], **values},
                              headers={"Origin": self.target.origin})

    def post_password(self, path, password, **fields):
        if error := password_error(password):
            raise CredentialsRejected(error)
        reply = self.post(path, self.form(path), password=password, **fields)
        if reply.status_code == 400 and (message := REJECTIONS.get(reply.headers.get("Pursuit-Password-Error"))):
            raise CredentialsRejected(message)
        return reply

    def signup(self, email, password):
        reply = self.post_password("/sign-up", password, email=email)
        if reply.status_code == 400:
            raise CredentialsRejected("Could not register. Check your email or try a different password.")
        require(reply.status_code == 200, "Could not register. Check signup availability or try signing in.")

    def recover(self, email):
        reply = self.post("/reset-password", self.form("/reset-password"), email=email)
        require(reply.status_code == 200, "Could not request a reset. Try again later.")

    def verify_mail(self, link, recovery=False):
        error = "Use the newest original Supabase email link for this workspace and action."
        require(len(link) <= 8192 and link.isascii() and not any(c.isspace() for c in link), error)
        parts = urlsplit(link)
        require(parts.scheme == "https" and parts.netloc == urlsplit(self.target.auth).netloc
                and parts.path == "/auth/v1/verify" and not parts.fragment, error)
        query = parse_qs(parts.query, keep_blank_values=True)
        kinds = ("recovery",) if recovery else ("signup", "email")
        require(len(query.get("token", [])) == 1 and query["token"][0]
                and len(query.get("type", [])) == 1 and query["type"][0] in kinds, error)
        destinations = query.get("redirect_to", [])
        require(len(destinations) == 1, error)
        destination = destinations[0]
        if recovery:
            require(re.fullmatch(re.escape(self.target.origin) + r"/reset-password/callback(?:/[A-Za-z0-9_-]{1,1024})?",
                                 destination), error)
        else:
            require(destination == self.target.origin + "/sign-up/confirmed", error)
        # Use the pinned project and canonical path. Never follow arbitrary mail redirects.
        result = self.http.get(self.target.auth + "/auth/v1/verify", params=query, follow_redirects=False)
        location = result.headers.get("location", "")
        require(result.status_code in (302, 303) and location.startswith(destination + "?"), error)
        codes = parse_qs(urlsplit(location).query).get("code", [])
        require(len(codes) == 1 and codes[0], error)
        path = urlsplit(destination).path
        reply = self.http.get(path, params={"code": codes[0]}, follow_redirects=False)
        redirect(reply, "/authenticator" if recovery else "/sign-in")

    def sign_in(self, email, password):
        reply = self.post("/sign-in", self.form("/sign-in"), email=email, password=password)
        require(reply.status_code == 303, "Check your email confirmation and password, then try again.")
        redirect(reply, "/authenticator")

    def factors(self):
        form = self.form("/authenticator")
        if not form.factors:
            require(form.values.get("enroll") == "yes")
            form = Fields(self.post("/authenticator", form, enroll="yes"), "/authenticator")
            require(form.values.get("factor") and re.fullmatch(r"[A-Z2-7]{16,128}=*", form.secret))
            form.factors.append(form.values["factor"])
        return form

    def verify(self, form, factor, code, recovery=False):
        require(factor in form.factors and re.fullmatch("[0-9]{6}", code), "Enter six digits.")
        reply = self.post("/authenticator", form, factor=factor, code=code)
        require(reply.status_code == 303, "Verification failed. Try the next code or restart sign-in.")
        redirect(reply, "/reset-password/finish" if recovery else "/")

    def reset(self, password):
        redirect(self.post_password("/reset-password/finish", password), "/sign-in")

    def save_profile(self, form, fields, tools):
        require(fields.get("name", "").strip(), "Enter your name.")
        names = {"name", "contact", "github", "linkedin", "portfolio", "career"}
        require(set(fields) == names and "version" in form.values)
        reply = self.post("/profile", form, version=form.values["version"],
                          tools="yes" if tools else "", **fields)
        require(reply.status_code == 303, "Profile could not be saved. Check links or reopen the latest profile.")

    def connect(self):
        """After explicit local consent, perform the existing DCR and PKCE flow."""
        callback = self.target.callback
        resource = self.target.origin + "/mcp"
        scope = "resume offline_access"
        registered = self.http.post("/register", json={
            "client_name": self.target.client, "redirect_uris": [callback],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "scope": scope, "token_endpoint_auth_method": "none"})
        require(registered.status_code == 201, "Registration failed. Verify the client callback port.")
        client_id = registered.json()["client_id"]
        verifier, state = token_urlsafe(48), token_urlsafe(32)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        reply = self.http.get("/authorize", params={
            "client_id": client_id, "redirect_uri": callback, "response_type": "code",
            "code_challenge": challenge, "code_challenge_method": "S256", "scope": scope,
            "resource": resource, "state": state})
        consent = reply.headers.get("location", "")
        require(reply.status_code == 302 and consent.startswith(self.target.origin + "/connect/client?"))
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        page = self.http.get("/connect/client", params={"request": handle})
        form = Fields(page, "/connect/client")
        require(form.values.get("request") == handle and f"<code>{callback}</code>" in page.text)
        reply = self.post("/connect/client", form, request=handle, allow="yes", manage="yes")
        location = reply.headers.get("location", "")
        require(reply.status_code == 303 and location.startswith(callback + "?"))
        query = parse_qs(urlsplit(location).query)
        require(query.get("state") == [state] and len(query.get("code", [])) == 1)
        # The same process owns the verifier and reads the return header. No loopback listener.
        return token_data(self.http.post("/token", data={
            "grant_type": "authorization_code", "client_id": client_id, "code": query["code"][0],
            "redirect_uri": callback, "code_verifier": verifier, "resource": resource}), client_id)
