"""Runtime readiness, schema verification, database bootstrap and pool bounds."""
import asyncio
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.testclient import TestClient

from hosted import bootstrap
from hosted.config import Settings
from hosted.store import Base, build_engine, database
from hosted.web import Readiness, create_app
from tests.hosted.test_paid_workspace import FakeIdentity, ORIGIN

AUTH = "https://example.supabase.co"


def make_settings(**overrides):
    values = dict(origin=ORIGIN, db_url="sqlite://", supabase_url=AUTH, supabase_key="test",
                  cookie_key=Fernet.generate_key().decode(), stripe_key="", stripe_price="",
                  stripe_webhook="", public_signup=True)
    values.update(overrides)
    return Settings(**values)


def base_env():
    return {"PUBLIC_URL": ORIGIN, "DATABASE_URL": "sqlite://", "SUPABASE_URL": AUTH,
            "SUPABASE_PUBLISHABLE_KEY": "test", "HOSTED_COOKIE_KEY": Fernet.generate_key().decode(),
            "PURSUIT_PUBLIC_SIGNUP": "true"}


class RuntimeConfiguration(unittest.TestCase):
    def test_from_env_defaults_and_cloud_run_values(self):
        with patch.dict(os.environ, base_env(), clear=True):
            defaults = Settings.from_env()
        self.assertEqual(defaults.schema_mode, "auto")
        self.assertEqual(defaults.guide_origin, "")
        self.assertEqual((defaults.db_pool_size, defaults.db_max_overflow), (3, 2))
        self.assertEqual((defaults.db_pool_timeout, defaults.db_connect_timeout), (30.0, 0))

        env = {**base_env(), "SCHEMA_MODE": "verify", "GUIDE_ORIGIN": "https://guide.example.test",
               "DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "1", "DB_POOL_TIMEOUT": "3",
               "DB_CONNECT_TIMEOUT": "5"}
        with patch.dict(os.environ, env, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.schema_mode, "verify")
        self.assertEqual(settings.guide_origin, "https://guide.example.test")
        self.assertEqual((settings.db_pool_size, settings.db_max_overflow), (2, 1))
        self.assertEqual((settings.db_pool_timeout, settings.db_connect_timeout), (3.0, 5))

    def test_schema_mode_and_guide_origin_validation(self):
        settings = make_settings()
        with self.assertRaises(RuntimeError):
            replace(settings, schema_mode="bootstrap")
        for value in ("https://guide.example.test/", "https://guide.example.test/path",
                      "https://guide.example.test?x=1", "https://guide.example.test#x",
                      "https://user:pass@guide.example.test", "http://guide.example.test",
                      "https://guide.example.test:8443", ""):
            with self.subTest(value=value):
                if value:
                    with self.assertRaises(RuntimeError):
                        replace(settings, guide_origin=value)
                else:
                    self.assertEqual(replace(settings, guide_origin=value).guide_origin, "")
        self.assertEqual(replace(settings, guide_origin="https://guide.example.test").guide_origin,
                         "https://guide.example.test")
        self.assertEqual(replace(settings, guide_origin="http://localhost:8788").guide_origin,
                         "http://localhost:8788")
        for key, value in (("SCHEMA_MODE", "invalid"), ("GUIDE_ORIGIN", "https://guide.example.test/path"),
                           ("DB_POOL_SIZE", "abc"), ("DB_POOL_TIMEOUT", "many")):
            with self.subTest(key=key), patch.dict(os.environ, {**base_env(), key: value}, clear=True):
                with self.assertRaises(RuntimeError):
                    Settings.from_env()

    def test_pool_bounds(self):
        settings = make_settings()
        for overrides in (
            {"db_pool_size": 0}, {"db_pool_size": 21}, {"db_pool_size": True},
            {"db_max_overflow": -1}, {"db_max_overflow": 21},
            {"db_pool_timeout": 0}, {"db_pool_timeout": 61}, {"db_pool_timeout": True},
            {"db_connect_timeout": -1}, {"db_connect_timeout": 61},
            {"db_pool_size": 11, "db_max_overflow": 10},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(RuntimeError):
                replace(settings, **overrides)
        for key, value in (("DB_POOL_SIZE", "0"), ("DB_MAX_OVERFLOW", "-1"),
                           ("DB_POOL_TIMEOUT", "0"), ("DB_CONNECT_TIMEOUT", "61")):
            with self.subTest(key=key), patch.dict(os.environ, {**base_env(), key: value}, clear=True):
                with self.assertRaises(RuntimeError):
                    Settings.from_env()

    def test_build_engine_pool_and_tls_options(self):
        with tempfile.TemporaryDirectory() as temp:
            url = f"sqlite:///{temp}/pool.db"
            engine = build_engine(url, pool_size=2, max_overflow=1, pool_timeout=3, connect_timeout=5)
            try:
                self.assertEqual(engine.pool.size(), 2)
                self.assertEqual(engine.pool._max_overflow, 1)
                self.assertEqual(engine.pool._timeout, 3)
            finally:
                engine.dispose()
        with patch("hosted.store.create_engine") as create:
            fake = Mock()
            fake.dialect.name = "postgresql"
            create.return_value = fake
            build_engine("postgresql://pb@aws-0-example.pooler.supabase.com:5432/postgres",
                         pool_size=2, max_overflow=1, pool_timeout=3, connect_timeout=5)
            kwargs = create.call_args.kwargs
            self.assertEqual(kwargs["pool_size"], 2)
            self.assertEqual(kwargs["max_overflow"], 1)
            self.assertEqual(kwargs["pool_timeout"], 3)
            self.assertEqual(kwargs["connect_args"]["sslmode"], "verify-full")
            self.assertTrue(kwargs["connect_args"]["sslrootcert"].endswith("prod-ca-2021.crt"))
            self.assertEqual(kwargs["connect_args"]["connect_timeout"], 5)
            build_engine("postgresql://pb@db.example.test:5432/postgres")
            kwargs = create.call_args.kwargs
            self.assertNotIn("connect_timeout", kwargs["connect_args"])
            self.assertEqual(kwargs["connect_args"], {"sslmode": "verify-full", "sslrootcert": "system"})
            build_engine("postgresql://pb@127.0.0.1:5432/postgres?sslmode=disable")
            kwargs = create.call_args.kwargs
            self.assertEqual(kwargs["connect_args"], {"sslmode": "disable"})

    def test_database_auto_and_verify_modes(self):
        with tempfile.TemporaryDirectory() as temp:
            auto_url = f"sqlite:///{temp}/auto.db"
            auto = database(auto_url)
            with auto() as db:
                self.assertEqual(db.execute(text("SELECT count(*) FROM pk_accounts")).scalar(), 0)
            verify_url = f"sqlite:///{temp}/verify.db"
            verify = database(verify_url, schema_mode="verify")
            with verify() as db:
                self.assertFalse(bootstrap.verify_shape(db.connection()))
            tables = sqlite3.connect(f"{temp}/verify.db").execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            self.assertEqual(tables, [])
            with self.assertRaises(ValueError):
                database(verify_url, schema_mode="other")


class RuntimeReadiness(unittest.TestCase):
    def test_health_and_ready_json_and_cache_policy(self):
        settings = make_settings()
        app = create_app(settings, database(settings.db_url), FakeIdentity())
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            health = client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json(), {"status": "alive"})
            self.assertEqual(health.headers["cache-control"], "no-store")
            self.assertNotIn("retry-after", health.headers)
            self.assertNotIn("access-control-allow-origin", health.headers)
            ready = client.get("/ready")
            self.assertEqual(ready.status_code, 200)
            self.assertEqual(ready.json(), {"status": "ready"})
            self.assertEqual(ready.headers["cache-control"], "no-store")
            self.assertNotIn("retry-after", ready.headers)
        # Cloud Run reserves some paths ending in "z", so none of ours may.
        self.assertEqual([route.path for route in app.routes if route.path.endswith("z")], [])

    def test_verify_mode_never_creates_tables_and_recovers_after_bootstrap(self):
        with tempfile.TemporaryDirectory() as temp:
            path = f"{temp}/fresh.db"
            url = f"sqlite:///{path}"
            settings = make_settings(db_url=url, schema_mode="verify")
            app = create_app(settings, identity=FakeIdentity())
            now = [100.0]
            app.state.readiness._clock = lambda: now[0]
            with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                unavailable = client.get("/ready")
                self.assertEqual(unavailable.status_code, 503)
                self.assertEqual(unavailable.json(), {"status": "unavailable"})
                self.assertEqual(unavailable.headers["retry-after"], "5")
                self.assertEqual(unavailable.headers["cache-control"], "no-store")
                self.assertEqual(sqlite3.connect(path).execute(
                    "SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [])
                for method, path_name, body in (("GET", "/sign-in", None),
                                                ("POST", "/mcp", {"jsonrpc": "2.0", "id": 1,
                                                                  "method": "tools/list"}),
                                                ("POST", "/register", {"redirect_uris": []})):
                    response = client.request(method, path_name, json=body)
                    self.assertEqual(response.status_code, 503, path_name)
                    self.assertEqual(response.json(), {"status": "unavailable"})
                    self.assertNotIn("www-authenticate", response.headers)
                self.assertEqual(client.get("/style.css").status_code, 200)

                output = io.StringIO()
                with patch.dict(os.environ, {"DATABASE_URL": url}), redirect_stdout(output):
                    self.assertEqual(bootstrap.main([]), 0)
                self.assertIn("Schema ready.", output.getvalue())
                # Failure backoff still answers from the short cache.
                self.assertEqual(client.get("/ready").status_code, 503)
                now[0] = 102.0
                recovered = client.get("/ready")
                self.assertEqual(recovered.status_code, 200)
                self.assertEqual(recovered.json(), {"status": "ready"})

    def test_bootstrap_does_not_silently_upgrade_an_old_shape(self):
        with tempfile.TemporaryDirectory() as temp:
            path = f"{temp}/old.db"
            url = f"sqlite:///{path}"
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE pk_accounts (id TEXT PRIMARY KEY)")
            connection.commit()
            connection.close()
            output = io.StringIO()
            with patch.dict(os.environ, {"DATABASE_URL": url}), redirect_stdout(output):
                self.assertEqual(bootstrap.main([]), 1)
            self.assertIn("Schema verification failed.", output.getvalue())
            columns = [row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(pk_accounts)")]
            self.assertEqual(columns, ["id"])

    def test_schema_shape_checks_required_columns(self):
        engine = build_engine("sqlite://")
        try:
            self.assertFalse(bootstrap.verify_schema(engine))
            Base.metadata.create_all(engine)
            self.assertTrue(bootstrap.verify_schema(engine))
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE pk_accounts DROP COLUMN paid_until"))
            self.assertFalse(bootstrap.verify_schema(engine))
        finally:
            engine.dispose()

    def test_bootstrap_verify_only_cli_and_invalid_runtime_role(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as temp:
            url = f"sqlite:///{temp}/cli.db"
            output = io.StringIO()
            with patch.dict(os.environ, {"DATABASE_URL": url}), redirect_stdout(output):
                self.assertEqual(bootstrap.main(["--verify-only"]), 1)
            self.assertIn("Schema verification failed.", output.getvalue())
            with patch.dict(os.environ, {"DATABASE_URL": url}), redirect_stdout(io.StringIO()):
                self.assertEqual(bootstrap.main([]), 0)
            env = {**os.environ, "DATABASE_URL": url}
            result = subprocess.run([sys.executable, "-m", "hosted.bootstrap", "--verify-only"],
                                    capture_output=True, text=True, env=env, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Schema ready.", result.stdout)
            output = io.StringIO()
            with patch.dict(os.environ, {"DATABASE_URL": url}), redirect_stdout(output):
                self.assertEqual(bootstrap.main(["--runtime-role", "bad role!"]), 1)
            self.assertIn("bootstrap or verification failed", output.getvalue())

    def test_request_event_on_error_path_excludes_path_and_query_canary(self):
        from starlette.applications import Starlette
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route
        from hosted.logs import RequestEvents

        async def fail(request):
            raise RuntimeError("canary-exception-text")

        async def ok(request):
            return PlainTextResponse("ok")

        app = Starlette(routes=[Route("/boom", fail), Route("/ok", ok)])
        app.add_middleware(RequestEvents)
        with TestClient(app, raise_server_exceptions=False) as client:
            with self.assertLogs("pursuit.events", level="INFO") as logs:
                failed = client.get("/boom?token=CANARY-QUERY-SECRET")
                success = client.get("/ok?code=CANARY-CODE-SECRET")
            self.assertEqual(failed.status_code, 500)
            self.assertEqual(success.status_code, 200)
            combined = "\n".join(logs.output)
            self.assertNotIn("canary", combined.lower())
            self.assertNotIn("CANARY", combined)
            payloads = [json.loads(line.split(":", 2)[2]) for line in logs.output]
            boom = [item for item in payloads if item["operation"] == "other"]
            self.assertEqual(boom[0]["status_class"], "5xx")
            self.assertTrue(any(item["status_class"] == "2xx" for item in payloads))

    def test_ready_cors_is_exact_and_host_is_trusted(self):
        guide = "https://guide.example.test"
        settings = make_settings(guide_origin=guide)
        app = create_app(settings, database(settings.db_url), FakeIdentity())
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            for origin, expected in ((None, None), (guide, guide),
                                     ("https://other.example.test", None),
                                     ("https://guide.example.test.evil", None)):
                headers = {"Origin": origin} if origin else {}
                response = client.get("/ready", headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Origin", response.headers.get("vary", ""))
                self.assertEqual(response.headers.get("access-control-allow-origin"), expected)
                self.assertEqual(response.headers.get("access-control-expose-headers"),
                                 "Retry-After" if expected else None)
                self.assertNotIn("access-control-allow-credentials", response.headers)
                if expected:
                    self.assertEqual(response.headers["access-control-allow-origin"], guide)
            health = client.get("/health", headers={"Origin": guide})
            self.assertNotIn("access-control-allow-origin", health.headers)
            preflight = client.options("/ready", headers={
                "Origin": guide, "Access-Control-Request-Method": "GET"})
            self.assertIn(preflight.status_code, (404, 405))
            self.assertNotIn("access-control-allow-origin", preflight.headers)
            mcp = client.post("/mcp", headers={"Origin": guide},
                              json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertNotIn("access-control-allow-origin", mcp.headers)
        for base in ("http://evil.example.test", "http://guide.example.test"):
            untrusted = TestClient(app, base_url=base)
            self.assertEqual(untrusted.get("/health").status_code, 400)
            self.assertEqual(untrusted.get("/ready").status_code, 400)

    def test_request_events_exclude_path_query_and_canary(self):
        settings = make_settings()
        app = create_app(settings, database(settings.db_url), FakeIdentity())
        with TestClient(app, base_url=ORIGIN) as client:
            with self.assertLogs("pursuit.events", level="INFO") as logs:
                response = client.get("/style.css?canary=SYNTHETIC-QUERY-TOKEN")
            self.assertEqual(response.status_code, 200)
            combined = "\n".join(logs.output)
            self.assertNotIn("canary", combined.lower())
            self.assertNotIn("SYNTHETIC-QUERY-TOKEN", combined)
            payloads = [json.loads(line.split(":", 2)[2]) for line in logs.output]
            asset = [item for item in payloads if item["operation"] == "asset"]
            self.assertEqual(len(asset), 1)
            self.assertEqual(asset[0]["status_class"], "2xx")
            self.assertRegex(asset[0]["correlation_id"], r"^[0-9a-f]{16}$")

    def test_readiness_coalesces_success_cache_and_bounded_failure_backoff(self):
        async def scenario():
            now = [0.0]
            calls = 0
            outcome = [False]

            async def check():
                nonlocal calls
                calls += 1
                await asyncio.sleep(0.01)
                return outcome[0]

            readiness = Readiness(check, success_ttl=10, failure_ttl=(1, 2, 4, 5),
                                  clock=lambda: now[0])
            results = await asyncio.gather(*(readiness.ensure() for _ in range(5)))
            self.assertEqual(results, [False] * 5)
            self.assertEqual(calls, 1)
            now[0] = 0.5
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 1)
            now[0] = 1.0
            outcome[0] = True
            self.assertTrue(await readiness.ensure())
            self.assertEqual(calls, 2)
            now[0] = 10.5
            self.assertTrue(await readiness.ensure())
            self.assertEqual(calls, 2)
            # A success resets the failure delay sequence.
            now[0] = 11.0
            outcome[0] = False
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 3)
            now[0] = 11.5
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 3)
            now[0] = 12.0
            outcome[0] = False
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 4)
            now[0] = 13.5
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 4)
            now[0] = 14.0
            self.assertFalse(await readiness.ensure())
            self.assertEqual(calls, 5)
            # The check timeout counts as an unavailable probe.
            async def slow():
                await asyncio.sleep(5)
                return True
            timeout_readiness = Readiness(slow, check_timeout=0.02, failure_ttl=(1,),
                                          clock=lambda: 50.0)
            self.assertFalse(await timeout_readiness.ensure())

        asyncio.run(scenario())

    def test_forwarded_headers_cannot_rewrite_issuer_or_redirect_host(self):
        settings = make_settings(origin="https://pursuit.example.test", public_signup=False,
                                 public_google=True, db_url="sqlite://")
        app = create_app(settings, database("sqlite://"), FakeIdentity())
        spoofed = {"X-Forwarded-Proto": "http", "X-Forwarded-Host": "evil.example.test",
                   "X-Forwarded-For": "203.0.113.9"}
        with TestClient(app, base_url=settings.origin, follow_redirects=False) as client:
            metadata = client.get("/.well-known/oauth-authorization-server", headers=spoofed)
            self.assertEqual(metadata.status_code, 200)
            self.assertEqual(metadata.json()["issuer"].rstrip("/"), settings.origin)
            self.assertTrue(metadata.json()["token_endpoint"].startswith(settings.origin + "/"))
            self.assertNotIn("evil.example.test", metadata.text)
            google = client.get("/auth/google", headers=spoofed)
            self.assertEqual(google.status_code, 303)
            self.assertTrue(google.headers["location"].startswith(settings.supabase_url + "/auth/v1/authorize?"))
            self.assertIn("redirect_to=" + settings.origin.replace(":", "%3A").replace("/", "%2F") + "%2Fauth%2Fgoogle%2Fcallback",
                          google.headers["location"])
            self.assertNotIn("evil.example.test", google.headers["location"])
            sign_in = client.get("/sign-in?connect=missing", headers=spoofed)
            self.assertEqual(sign_in.status_code, 400)
            self.assertNotIn("evil.example.test", sign_in.text)
            untrusted = TestClient(app, base_url="https://evil.example.test")
            self.assertEqual(untrusted.get("/health", headers={
                "X-Forwarded-Host": "pursuit.example.test", "X-Forwarded-Proto": "https"}).status_code, 400)

    def test_engine_disposed_only_when_application_owns_it(self):
        with tempfile.TemporaryDirectory() as temp:
            url = f"sqlite:///{temp}/owned.db"
            settings = make_settings(db_url=url)
            app = create_app(settings, identity=FakeIdentity())
            engine = app.state.engine
            self.assertIsNotNone(engine)
            with patch.object(engine, "dispose", wraps=engine.dispose) as dispose:
                with TestClient(app, base_url=ORIGIN) as client:
                    self.assertEqual(client.get("/ready").status_code, 200)
                self.assertEqual(dispose.call_count, 1)
            sessions = database(url)
            supplied_engine = sessions.kw["bind"]
            app2 = create_app(settings, sessions, FakeIdentity())
            self.assertIsNone(app2.state.engine)
            with patch.object(supplied_engine, "dispose", wraps=supplied_engine.dispose) as dispose:
                with TestClient(app2, base_url=ORIGIN) as client:
                    self.assertEqual(client.get("/ready").status_code, 200)
                self.assertEqual(dispose.call_count, 0)
            supplied_engine.dispose()


def loopback_test_url(url):
    parts = urlsplit(url)
    if parts.hostname not in ("localhost", "127.0.0.1", "::1"):
        return url
    query = parse_qsl(parts.query, keep_blank_values=True)
    if not any(key == "sslmode" for key, _ in query):
        query.append(("sslmode", "disable"))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class PostgresRuntime(unittest.TestCase):
    """Run with an ephemeral Postgres URL in POSTGRES_TEST_URL to prove no runtime DDL."""

    def setUp(self):
        raw = os.environ.get("POSTGRES_TEST_URL", "").strip()
        if not raw:
            self.skipTest("Set POSTGRES_TEST_URL to a disposable PostgreSQL database")
        self.admin_url = loopback_test_url(raw)
        parts = urlsplit(self.admin_url)
        self.runtime_role = "pursuit_runtime_test"
        from urllib.parse import quote
        auth = f"{self.runtime_role}:{quote('synthetic-test-password', safe='')}"
        host = parts.netloc.rsplit("@", 1)[-1]
        self.runtime_url = urlunsplit((parts.scheme, f"{auth}@{host}", parts.path,
                                       parts.query, parts.fragment))
        self.admin = build_engine(self.admin_url, pool_size=1, max_overflow=0)
        self.runtime = build_engine(self.runtime_url, pool_size=2, max_overflow=1,
                                    pool_timeout=3, connect_timeout=5)
        self.addCleanup(self.cleanup)
        with self.admin.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS pursuit_private CASCADE"))
            conn.execute(text("DROP ROLE IF EXISTS pursuit_runtime_test"))
            conn.execute(text("CREATE ROLE pursuit_runtime_test LOGIN PASSWORD 'synthetic-test-password'"))

    def cleanup(self):
        self.runtime.dispose()
        with self.admin.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS pursuit_private CASCADE"))
            conn.execute(text("DROP ROLE IF EXISTS pursuit_runtime_test"))
        self.admin.dispose()

    def test_runtime_role_has_no_ddl_privileges_and_bootstrap_recovers(self):
        self.assertFalse(bootstrap.verify_schema(self.runtime))
        with self.admin.connect() as conn:
            self.assertIsNone(conn.scalar(text("SELECT to_regnamespace('pursuit_private')")))

        settings = make_settings(db_url=self.runtime_url, schema_mode="verify")
        app = create_app(settings, identity=FakeIdentity())
        now = [100.0]
        app.state.readiness._clock = lambda: now[0]
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 503)
            self.assertEqual(client.get("/mcp").status_code, 503)
            with self.admin.connect() as conn:
                self.assertIsNone(conn.scalar(text("SELECT to_regnamespace('pursuit_private')")))

            output = io.StringIO()
            with patch.dict(os.environ, {"DATABASE_URL": self.admin_url}), redirect_stdout(output):
                self.assertEqual(bootstrap.main(["--runtime-role", self.runtime_role]), 0)
            self.assertIn("Schema ready.", output.getvalue())

            now[0] = 102.0
            self.assertEqual(client.get("/ready").status_code, 200)

        with self.runtime.connect() as conn:
            self.assertFalse(conn.scalar(text(
                "SELECT has_schema_privilege(current_user, 'pursuit_private', 'CREATE')")))
            self.assertTrue(conn.scalar(text(
                "SELECT has_schema_privilege(current_user, 'pursuit_private', 'USAGE')")))
            self.assertTrue(conn.scalar(text(
                "SELECT has_table_privilege(current_user, 'pursuit_private.pk_accounts', 'SELECT')")))
        with self.assertRaises(SQLAlchemyError):
            with self.runtime.begin() as conn:
                conn.execute(text("CREATE TABLE pursuit_private.runtime_ddl (id integer)"))


if __name__ == "__main__":
    unittest.main()
