"""Claude's OAuth grants are separate from Supabase sign-in credentials."""
import re
from hashlib import sha256
from secrets import token_urlsafe
from time import time

from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError, RefreshToken,
    RegistrationError, TokenError, construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from app import UserError
from hosted.store import Account, Authorization, Grant, OAuthClient

SCOPE = "resume"
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 30 * 86400


def digest(value):
    return sha256(value.encode()).hexdigest()


class ClaudeOAuth:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings
        self.resource = settings.origin + "/mcp"

    async def get_client(self, client_id):
        with self.sessions() as db:
            row = db.get(OAuthClient, client_id)
            return OAuthClientInformationFull.model_validate(row.configuration) if row else None

    async def register_client(self, client_info):
        if not client_info.redirect_uris or any(
            str(uri) != self.settings.claude_redirect for uri in client_info.redirect_uris
        ):
            raise RegistrationError("invalid_redirect_uri", "Only the configured Claude callback is supported.")
        with self.sessions.begin() as db:
            db.add(OAuthClient(id=client_info.client_id, configuration=client_info.model_dump(mode="json")))

    async def authorize(self, client, params: AuthorizationParams):
        if params.resource not in (None, self.resource):
            raise AuthorizeError("invalid_request", "Choose the Pursuit Kit MCP resource.")
        if str(params.redirect_uri) != self.settings.claude_redirect:
            raise AuthorizeError("invalid_request", "Use the configured Claude callback.")
        if params.scopes and set(params.scopes) != {SCOPE}:
            raise AuthorizeError("invalid_scope", "Pursuit Kit supports only the resume scope.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", params.code_challenge):
            raise AuthorizeError("invalid_request", "Provide an S256 PKCE challenge.")
        handle = token_urlsafe(32)
        with self.sessions.begin() as db:
            db.execute(delete(Authorization).where(Authorization.expires <= int(time())))
            db.add(Authorization(id=digest(handle), expires=int(time()) + 600,
                                 data={"client_id": client.client_id, "params": params.model_dump(mode="json")}))
        return construct_redirect_uri(self.settings.origin + "/connect/claude", request=handle)

    def pending(self, handle):
        with self.sessions() as db:
            row = db.get(Authorization, digest(handle))
            return bool(row and row.expires > time() and "params" in row.data)

    def consent(self, handle, user_id, allow):
        with self.sessions.begin() as db:
            row = db.get(Authorization, digest(handle), with_for_update=True)
            if not row or row.expires <= time() or "params" not in row.data:
                raise UserError("This Claude connection request expired. Start it again in Claude.")
            params = AuthorizationParams.model_validate(row.data["params"])
            if not allow:
                db.delete(row)
                return construct_redirect_uri(str(params.redirect_uri), error="access_denied", state=params.state)
            account = db.get(Account, user_id, with_for_update=True)
            if not account or not account.paid:
                raise UserError("Activate your Pursuit Kit test subscription before connecting Claude.")
            code = token_urlsafe(32)
            expiry = int(time()) + 120
            issued = AuthorizationCode(code=code, client_id=row.data["client_id"], subject=user_id,
                                       scopes=[SCOPE], expires_at=expiry, code_challenge=params.code_challenge,
                                       redirect_uri=params.redirect_uri, resource=self.resource,
                                       redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly)
            db.add(Authorization(id=digest(code), expires=expiry,
                                 data=issued.model_dump(mode="json", exclude={"code"})))
            db.delete(row)
            return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    async def load_authorization_code(self, client, authorization_code):
        with self.sessions() as db:
            row = db.get(Authorization, digest(authorization_code))
            if row and row.expires > time() and "subject" in row.data and row.data["client_id"] == client.client_id:
                return AuthorizationCode(code=authorization_code, **row.data)
        return None

    async def exchange_authorization_code(self, client, authorization_code):
        with self.sessions.begin() as db:
            account = db.get(Account, authorization_code.subject, with_for_update=True)
            row = db.get(Authorization, digest(authorization_code.code), with_for_update=True)
            if not row or row.expires <= time() or not account or not account.paid:
                raise TokenError("invalid_grant", "This authorization expired or paid access is inactive.")
            db.delete(row)
            return self.issue(db, client.client_id, account.id)

    def issue(self, db, client_id, owner):
        access, refresh = token_urlsafe(32), token_urlsafe(32)
        now = int(time())
        db.add(Grant(access=digest(access), refresh=digest(refresh), owner=owner, client_id=client_id,
                     access_until=now + ACCESS_SECONDS, refresh_until=now + REFRESH_SECONDS))
        return OAuthToken(access_token=access, refresh_token=refresh, expires_in=ACCESS_SECONDS, scope=SCOPE)

    async def load_refresh_token(self, client, refresh_token):
        with self.sessions() as db:
            row = db.scalar(select(Grant).where(Grant.refresh == digest(refresh_token), Grant.client_id == client.client_id))
            if row and row.refresh_until > time():
                return RefreshToken(token=refresh_token, client_id=row.client_id, subject=row.owner, scopes=[SCOPE],
                                    expires_at=row.refresh_until, resource=self.resource)
        return None

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        with self.sessions.begin() as db:
            account = db.get(Account, refresh_token.subject, with_for_update=True)
            row = db.scalar(select(Grant).where(Grant.refresh == digest(refresh_token.token),
                                                Grant.client_id == client.client_id).with_for_update())
            if not row or row.refresh_until <= time() or not account or not account.paid:
                raise TokenError("invalid_grant", "Reconnect Claude after restoring your paid access.")
            db.delete(row)
            return self.issue(db, client.client_id, account.id)

    def lookup_access(self, token):
        with self.sessions() as db:
            row = db.get(Grant, digest(token))
            if row and row.access_until > time():
                return AccessToken(token=token, client_id=row.client_id, subject=row.owner, scopes=[SCOPE],
                                   expires_at=row.access_until, resource=self.resource)
        return None

    async def load_access_token(self, token):
        return await run_in_threadpool(self.lookup_access, token)

    async def revoke_token(self, token):
        column = Grant.refresh if isinstance(token, RefreshToken) else Grant.access
        with self.sessions.begin() as db:
            db.execute(delete(Grant).where(column == digest(token.token), Grant.client_id == token.client_id))

    def disconnect(self, owner):
        with self.sessions.begin() as db:
            db.get(Account, owner, with_for_update=True)
            db.execute(delete(Grant).where(Grant.owner == owner))
            for row in db.scalars(select(Authorization).where(Authorization.expires > int(time()))):
                if row.data.get("subject") == owner:
                    db.delete(row)
