"""Supabase handles passwords, MFA secrets, challenges, and recovery emails."""
import logging
from secrets import token_hex

import httpx
import jwt
from jwt import PyJWKClient

from hosted.passwords import REJECTIONS


class IdentityError(ValueError):
    pass


def verify_google_session(identity, token, claims):
    """Require a verified provider identity, never user-editable profile metadata."""
    if (claims.get("app_metadata", {}).get("provider") != "google"
            or not any(entry.get("method") == "oauth" for entry in claims.get("amr", []))):
        raise IdentityError("Sign in with Google to continue.")
    user = identity.call("GET", "/user", token=token)
    email = (claims.get("email") or "").lower()
    if (email and user.get("id") == claims["sub"] and user.get("email_confirmed_at")
            and (user.get("email") or "").lower() == email):
        for linked in user.get("identities", []):
            data = linked.get("identity_data") or {}
            if (linked.get("provider") == "google" and data.get("email_verified") is True
                    and (data.get("email") or "").lower() == email):
                return
    raise IdentityError("Use a verified Google account to continue.")


class AuthRequestError(IdentityError):
    """Only fixed operation names and recognized codes may cross this boundary."""

    def __init__(self, operation, status, code):
        ref = token_hex(6)
        logging.getLogger(__name__).warning("Auth failure operation=%s status=%s code=%s ref=%s",
                                            operation, status, code, ref)
        # Keep account existence and suspension details in operator logs only.
        public_code = "invalid_credentials" if code in {"user_not_found", "user_banned"} else code
        if status == 429 or code == "over_request_rate_limit":
            message = "Too many requests. Wait a few minutes before trying again."
        elif operation == "password_sign_in":
            message = {
                "invalid_credentials": "The email or password was not accepted. Check both and try again.",
                "email_not_confirmed": "Confirm your email using the latest signup message, then sign in.",
                "email_provider_disabled": "Email sign-in is disabled. Contact the workspace operator.",
                "captcha_failed": "The sign-in service requires a CAPTCHA check. Contact the workspace operator.",
            }.get(public_code, "The sign-in service could not process the request. Share the reference with the operator.")
        else:
            message = "Could not load your authenticator details. Sign in again or contact the workspace operator."
        super().__init__(f"{message} Reference {ref} ({operation} / {status} / {public_code}).")


AUTH_CODES = {
    "invalid_credentials", "email_not_confirmed", "email_provider_disabled", "captcha_failed",
    "over_request_rate_limit", "unexpected_failure", "request_timeout", "user_banned",
    "bad_jwt", "session_not_found", "session_expired", "user_not_found", "provider_disabled",
}


class PasswordRejected(IdentityError):
    def __init__(self, code):
        super().__init__(REJECTIONS[code])
        self.code = code


class SupabaseIdentity:
    def __init__(self, settings):
        self.settings = settings
        self.base = settings.supabase_url + "/auth/v1"
        self.keys = PyJWKClient(self.base + "/.well-known/jwks.json", timeout=6)

    def call(self, method, path, data=None, token=None):
        operation = {("POST", "/token?grant_type=password"): "password_sign_in",
                     ("GET", "/user"): "factor_lookup"}.get((method, path))
        headers = {"apikey": self.settings.supabase_key}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            response = httpx.request(method, self.base + path, json=data, headers=headers, timeout=8)
        except httpx.RequestError as exc:
            if operation:
                raise AuthRequestError(operation, 0, "transport_error") from None
            raise IdentityError("The sign-in service is unavailable. Try again shortly.") from exc
        if response.is_error:
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            code = (payload.get("error_code") or payload.get("code")) if isinstance(payload, dict) else None
            if operation:
                safe = code if isinstance(code, str) and code in AUTH_CODES else "unknown"
                raise AuthRequestError(operation, response.status_code, safe)
            if data and "password" in data and (path.startswith("/signup?") or path == "/user"):
                if isinstance(code, str) and code in REJECTIONS:
                    raise PasswordRejected(code)
            raise IdentityError("Supabase could not complete this sign-in step. Check your details or try again.")
        return response.json() if response.content else {}

    def claims(self, token, require_mfa=True):
        try:
            claims = jwt.decode(token, self.keys.get_signing_key_from_jwt(token).key,
                                algorithms=["ES256", "RS256"], issuer=self.base, audience="authenticated",
                                options={"require": ["sub", "exp", "iat", "iss", "aud"]})
        except jwt.PyJWTError as exc:
            raise IdentityError("Your session expired. Sign in again.") from exc
        if (claims.get("role") != "authenticated" or claims.get("client_id")
                or (require_mfa and claims.get("aal") != "aal2")):
            raise IdentityError("Complete authenticator verification to continue.")
        return claims

    def sign_in(self, email, password):
        return self.call("POST", "/token?grant_type=password", {"email": email, "password": password})["access_token"]

    def factors(self, token):
        user = self.call("GET", "/user", token=token)
        if self.settings.public_signup and (not user.get("email") or not user.get("email_confirmed_at")):
            raise IdentityError("Confirm your email before setting up your authenticator.")
        if self.settings.owner_id and ((self.settings.owner_id != "signup" and user.get("id") != self.settings.owner_id)
                or not user.get("email_confirmed_at")
                or (user.get("email") or "").lower() != self.settings.owner_email):
            raise IdentityError("Use the verified workspace account.")
        return user.get("factors", [])

    def enroll(self, token):
        return self.call("POST", "/factors", {"factor_type": "totp", "friendly_name": "Pursuit Kit"}, token)

    def verify(self, token, factor, code):
        challenge = self.call("POST", f"/factors/{factor}/challenge", {}, token)
        return self.call("POST", f"/factors/{factor}/verify",
                         {"challenge_id": challenge["id"], "code": code}, token)["access_token"]
