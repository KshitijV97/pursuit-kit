"""One rotating grant per hosted client. Never fall back to plaintext files."""
from contextlib import contextmanager
import json
from pathlib import Path
from time import time

from desktop.account import SetupError, token_data


class Vault:
    def __init__(self, target):
        from keyring.backends.macOS import Keyring
        self.keychain = Keyring()
        self.service = "Pursuit Kit harness " + target.origin
        self.client = target.client

    @contextmanager
    def locked(self):
        # Multiple editor sessions can share a rotating refresh token.
        import fcntl
        root = Path.home() / "Library/Application Support/Pursuit Kit"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / "refresh.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def read(self):
        value = self.keychain.get_password(self.service, self.client)
        return json.loads(value) if value else None

    def save(self, grant):
        self.keychain.set_password(self.service, self.client, json.dumps(grant))

    def revoke(self, http, grant):
        if grant:
            result = http.post("/revoke", data={"token": grant["refresh"], "client_id": grant["id"],
                                               "token_type_hint": "refresh_token", "client_secret": ""})
            if result.status_code != 200:
                raise SetupError("Revocation failed. Retry disconnect.")

    def replace(self, http, grant):
        with self.locked():
            try:
                self.revoke(http, self.read())
                self.save(grant)
            except Exception:
                self.revoke(http, grant)
                raise

    def disconnect(self, http):
        with self.locked():
            grant = self.read()
            if grant:
                self.revoke(http, grant)
                self.keychain.delete_password(self.service, self.client)

    def access(self, http):
        with self.locked():
            grant = self.read()
            if not grant:
                raise SetupError("Run start_onboarding first.")
            if grant["expires"] <= time() + 60:
                response = http.post("/token", data={"grant_type": "refresh_token",
                                    "client_id": grant["id"], "refresh_token": grant["refresh"]})
                grant = token_data(response, grant["id"])
                self.save(grant)
            return grant["access"]
