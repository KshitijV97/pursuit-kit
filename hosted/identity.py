"""Supabase handles passwords, MFA secrets, challenges, and recovery emails."""
import httpx
import jwt
from jwt import PyJWKClient

from hosted.passwords import REJECTIONS


class IdentityError(ValueError):
    pass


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
        headers = {"apikey": self.settings.supabase_key}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            response = httpx.request(method, self.base + path, json=data, headers=headers, timeout=8)
        except httpx.RequestError as exc:
            raise IdentityError("The sign-in service is unavailable. Try again shortly.") from exc
        if response.is_error:
            if data and "password" in data and (path.startswith("/signup?") or path == "/user"):
                try:
                    payload = response.json()
                except ValueError:
                    payload = {}
                code = payload.get("error_code") if isinstance(payload, dict) else None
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
