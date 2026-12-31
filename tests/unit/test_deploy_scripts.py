"""Dry-run, validation and fail-closed checks for Cloud Run operator scripts."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy" / "cloud-run"
sys.path.insert(0, str(DEPLOY))
import common  # noqa: E402
import preflight  # noqa: E402
import build  # noqa: E402
import bootstrap  # noqa: E402
import release  # noqa: E402
import smoke  # noqa: E402
import rollback  # noqa: E402
sys.path.pop(0)

ORIGIN = "https://pursuit-kit-email.run.app"
GUIDE = "https://pursuit-kit-guide.pages.dev"
SUPABASE = "https://demo-project.supabase.co"
DIGEST = ("asia-south1-docker.pkg.dev/pursuit-kit-test/pursuit/"
          "pursuit-kit@sha256:" + "a" * 64)
ENV_TEXT = f"""# reviewed nonsecret release environment
PUBLIC_URL: {ORIGIN}
SUPABASE_URL: {SUPABASE}
GUIDE_ORIGIN: {GUIDE}
SCHEMA_MODE: verify
PURSUIT_PUBLIC_SIGNUP: "true"
INLINE_CONNECT_LOGIN: "false"
"""


class DeployScripts(unittest.TestCase):
    def setUp(self):
        self.head = common.git_head()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env_file = Path(self.temp.name) / "email.env.yaml"
        self.env_file.write_text(ENV_TEXT)

    def common_args(self, **overrides):
        values = {
            "environment": "email-staging", "project": "pursuit-kit-test",
            "region": "asia-south1", "service": "pursuit-kit-email",
            "mode": "email", "sha": self.head, "expected-origin": ORIGIN,
        }
        values.update(overrides)
        args = []
        for key, value in values.items():
            if value is not None:
                args += ["--" + key, value]
        return args

    def run_script(self, module, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = module.run(args)
        return code, out.getvalue() + err.getvalue()

    def test_environment_is_required_and_dry_run_is_default(self):
        for module in (preflight, build, bootstrap, release, smoke, rollback):
            with self.subTest(module=module.__name__):
                with self.assertRaises(SystemExit):
                    module.run([])
                with patch.object(preflight, "git_dirty", return_value=False):
                    code, output = self.run_script(module, ["--environment", "email-staging"])
                self.assertEqual(code, 0, output)
                self.assertIn("DRY RUN [email-staging]", output)
                self.assertNotIn("APPLY [", output)

    def test_dry_run_never_calls_cloud_or_network_runners(self):
        with patch.object(preflight, "git_dirty", return_value=False), \
                patch.object(build, "run_checked", side_effect=AssertionError("docker")), \
                patch.object(bootstrap, "run_checked", side_effect=AssertionError("gcloud")), \
                patch.object(release, "run_checked", side_effect=AssertionError("gcloud")), \
                patch.object(rollback, "run_checked", side_effect=AssertionError("gcloud")), \
                patch.object(smoke, "request", side_effect=AssertionError("http")):
            for module, args in (
                (preflight, self.common_args() + ["--nonsecret-env", str(self.env_file),
                                                  "--image", DIGEST]),
                (build, self.common_args()),
                (bootstrap, self.common_args() + ["--image", DIGEST,
                    "--bootstrap-account", "pursuit-bootstrap@pursuit-kit-test.iam.gserviceaccount.com",
                    "--runtime-role", "pursuit_app", "--db-secret", "pursuit-email-db:3"]),
                (release, self.common_args() + ["--image", DIGEST, "--nonsecret-env", str(self.env_file),
                    "--runtime-account", "pursuit-runtime@pursuit-kit-test.iam.gserviceaccount.com",
                    "--db-secret", "pursuit-email-db:3", "--supabase-secret", "pursuit-email-supabase:2",
                    "--cookie-secret", "pursuit-email-cookie:4"]),
                (smoke, self.common_args() + ["--guide-origin", GUIDE,
                    "--bearer-token-env", "SYNTHETIC_SMOKE_TOKEN"]),
                (rollback, self.common_args() + ["--previous-revision", "pursuit-kit-email-00001-abc"]),
            ):
                with self.subTest(module=module.__name__):
                    code, output = self.run_script(module, args)
                    self.assertEqual(code, 0, output)
                    self.assertIn("DRY RUN", output)
                    self.assertNotIn("APPLY [", output)

    def test_dry_run_prints_expected_resources_and_never_secret_content(self):
        code, output = self.run_script(preflight, self.common_args() + [
            "--nonsecret-env", str(self.env_file), "--image", DIGEST])
        self.assertEqual(code, 0, output)
        self.assertIn("pursuit-kit-email", output)
        self.assertIn("asia-south1", output)
        self.assertIn("nonsecret environment file validated: yes", output)
        self.assertIn("Dockerfile python base pinned by digest: yes", output)

        code, output = self.run_script(release, self.common_args() + [
            "--image", DIGEST, "--nonsecret-env", str(self.env_file),
            "--runtime-account", "pursuit-runtime@pursuit-kit-test.iam.gserviceaccount.com",
            "--db-secret", "pursuit-email-db:3", "--supabase-secret", "pursuit-email-supabase:2",
            "--cookie-secret", "pursuit-email-cookie:4"])
        self.assertEqual(code, 0, output)
        self.assertIn("--cpu 1 --memory 512Mi --concurrency 4 --timeout 120s", output)
        self.assertIn("--min 0 --max 2 --cpu-throttling", output)
        self.assertIn("--no-allow-unauthenticated", output)
        self.assertIn("DATABASE_URL=pursuit-email-db:3", output)
        self.assertIn("HOSTED_COOKIE_KEY=pursuit-email-cookie:4", output)
        self.assertNotIn("pursuit-email-db:latest", output)
        self.assertNotIn("synthetic-secret", output)

        code, output = self.run_script(release, self.common_args() + [
            "--phase", "update", "--image", DIGEST, "--nonsecret-env", str(self.env_file),
            "--runtime-account", "pursuit-runtime@pursuit-kit-test.iam.gserviceaccount.com",
            "--db-secret", "pursuit-email-db:3", "--supabase-secret", "pursuit-email-supabase:2",
            "--cookie-secret", "pursuit-email-cookie:4"])
        self.assertEqual(code, 0, output)
        self.assertIn("--no-traffic", output)
        self.assertNotIn("--no-allow-unauthenticated", output)
        self.assertIn("update-traffic", output)
        self.assertIn("<new-revision>=100", output)

        code, output = self.run_script(bootstrap, self.common_args() + [
            "--image", DIGEST,
            "--bootstrap-account", "pursuit-bootstrap@pursuit-kit-test.iam.gserviceaccount.com",
            "--runtime-role", "pursuit_app", "--db-secret", "pursuit-email-db:3"])
        self.assertEqual(code, 0, output)
        self.assertIn("run jobs", output)
        self.assertIn("hosted.bootstrap", output)
        self.assertIn("pursuit_app", output)
        self.assertIn("DATABASE_URL=pursuit-email-db:3", output)
        self.assertIn("no secret value in arguments", output)

        code, output = self.run_script(build, self.common_args())
        self.assertEqual(code, 0, output)
        self.assertIn("docker build --platform linux/amd64 -t pursuit-kit:" + self.head[:12], output)
        code, output = self.run_script(rollback, self.common_args() + [
            "--previous-revision", "pursuit-kit-email-00001-abc"])
        self.assertEqual(code, 0, output)
        self.assertIn("--to-revisions pursuit-kit-email-00001-abc=100", output)
        code, output = self.run_script(smoke, self.common_args() + ["--guide-origin", GUIDE])
        self.assertEqual(code, 0, output)
        self.assertIn("/health", output)
        self.assertIn("/ready", output)
        self.assertIn("/mcp", output)
        self.assertIn("Origin " + GUIDE, output)

    def test_apply_requires_complete_target(self):
        for module in (preflight, build, bootstrap, release, smoke, rollback):
            with self.subTest(module=module.__name__):
                code, output = self.run_script(module, ["--environment", "email-staging", "--apply"])
                self.assertEqual(code, 2, output)
                self.assertIn("ERROR:", output)
        code, output = self.run_script(release, self.common_args() + ["--apply"])
        # Complete target but missing digest/env/account/secret inputs still fails closed.
        self.assertEqual(code, 2, output)

    def test_mismatches_and_unpinned_inputs_fail_closed(self):
        code, output = self.run_script(build, self.common_args(**{"sha": "0" * 40}))
        self.assertEqual(code, 2, output)
        self.assertIn("Git SHA mismatch", output)
        code, output = self.run_script(preflight, self.common_args(**{
            "expected-origin": "http://pursuit-kit-email.run.app"}))
        self.assertEqual(code, 2, output)
        code, output = self.run_script(release, self.common_args(**{"mode": "google"}) + [
            "--nonsecret-env", str(self.env_file)])
        self.assertEqual(code, 2, output)
        self.assertIn("PURSUIT_PUBLIC_GOOGLE", output)
        code, output = self.run_script(release, self.common_args(**{
            "expected-origin": "https://other.run.app"}) + ["--nonsecret-env", str(self.env_file)])
        self.assertEqual(code, 2, output)
        self.assertIn("Origin mismatch", output)
        code, output = self.run_script(release, self.common_args() + [
            "--image", "pursuit-kit:local", "--nonsecret-env", str(self.env_file)])
        self.assertEqual(code, 2, output)
        self.assertIn("digest", output)
        code, output = self.run_script(release, self.common_args() + [
            "--image", DIGEST, "--nonsecret-env", str(self.env_file),
            "--db-secret", "pursuit-email-db:latest"])
        self.assertEqual(code, 2, output)
        self.assertIn("pinned numeric version", output)
        code, output = self.run_script(rollback, self.common_args() + ["--apply"])
        self.assertEqual(code, 2, output)
        self.assertIn("--previous-revision", output)
        code, output = self.run_script(bootstrap, self.common_args() + [
            "--apply", "--image", DIGEST])
        self.assertEqual(code, 2, output)
        self.assertIn("--bootstrap-account", output)

    def test_env_parser_rejects_secret_or_unknown_settings(self):
        for bad in (
            ENV_TEXT + "DATABASE_URL: postgresql://secret\n",
            ENV_TEXT + "PURSUIT_OWNER_EMAIL: owner@example.test\n",
            ENV_TEXT + "RANDOM_SETTING: x\n",
            ENV_TEXT.replace("SCHEMA_MODE: verify", "SCHEMA_MODE: auto"),
            ENV_TEXT.replace("PURSUIT_PUBLIC_SIGNUP: \"true\"", "PURSUIT_PUBLIC_SIGNUP: \"false\""),
            ENV_TEXT.replace("PUBLIC_URL: " + ORIGIN, "PUBLIC_URL: https://other.run.app"),
            ENV_TEXT + "INLINE_CONNECT_LOGIN: maybe\n",
        ):
            with self.subTest(text=bad[:160]), self.assertRaises(common.ReleaseError):
                common.parse_env_values(bad, mode="email", expected_origin=ORIGIN)
        values = common.parse_env_values(ENV_TEXT, mode="email", expected_origin=ORIGIN)
        self.assertEqual(values["PUBLIC_URL"], ORIGIN)
        self.assertEqual(values["SCHEMA_MODE"], "verify")

    def test_validators_enforce_pinned_digest_secret_and_origin(self):
        self.assertEqual(common.validate_image_digest(DIGEST), DIGEST)
        for bad in ("pursuit-kit:local", "pursuit-kit:latest", "@sha256:" + "a" * 63):
            with self.assertRaises(common.ReleaseError):
                common.validate_image_digest(bad)
        self.assertEqual(common.validate_secret_ref("pursuit-email-db:3", "db"), "pursuit-email-db:3")
        for bad in ("pursuit-email-db", "pursuit-email-db:latest", "pursuit-email-db:0",
                    "pursuit-email-db:3;DROP"):
            with self.assertRaises(common.ReleaseError):
                common.validate_secret_ref(bad, "db")
        self.assertEqual(common.validate_origin(ORIGIN), ORIGIN)
        for bad in ("http://pursuit-kit-email.run.app", ORIGIN + "/", ORIGIN + "/path",
                    ORIGIN + "?x=1", ORIGIN + "#x", "https://user:pass@pursuit-kit-email.run.app",
                    "https://pursuit-kit-email.run.app:8443"):
            with self.assertRaises(common.ReleaseError):
                common.validate_origin(bad)



    def test_apply_paths_are_parameterized_and_can_be_mocked_without_cloud(self):
        release_checks = self.common_args() + [
            "--image", DIGEST, "--nonsecret-env", str(self.env_file),
            "--runtime-account", "pursuit-runtime@pursuit-kit-test.iam.gserviceaccount.com",
            "--db-secret", "pursuit-email-db:3", "--supabase-secret", "pursuit-email-supabase:2",
            "--cookie-secret", "pursuit-email-cookie:4", "--apply"]
        with patch.object(release, "run_checked") as runner:
            code, output = self.run_script(release, release_checks)
        self.assertEqual(code, 0, output)
        command = runner.call_args.args[0]
        self.assertEqual(command[:3], ["gcloud", "run", "deploy"])
        self.assertIn("--no-allow-unauthenticated", command)
        self.assertIn("--set-secrets", command)
        self.assertNotIn("synthetic-secret", " ".join(command))

        real_run = subprocess.run

        def fake_cloud_run(command, *args, **kwargs):
            if command[0] == "gcloud":
                return SimpleNamespace(stdout="pursuit-kit-email-00007-new\n", returncode=0)
            return real_run(command, *args, **kwargs)

        with patch.object(release, "run_checked") as runner, patch.object(
                release.subprocess, "run", side_effect=fake_cloud_run):
            code, output = self.run_script(release, release_checks + ["--phase", "update"])
        self.assertEqual(code, 0, output)
        self.assertEqual(runner.call_count, 2)
        self.assertIn("--no-traffic", runner.call_args_list[0].args[0])
        promote = runner.call_args_list[1].args[0]
        self.assertIn("pursuit-kit-email-00007-new=100", promote)
        self.assertEqual(promote[:5], ["gcloud", "run", "services", "update-traffic",
                                       "pursuit-kit-email"])

        with patch.object(bootstrap, "run_checked") as runner:
            code, output = self.run_script(bootstrap, self.common_args() + [
                "--apply", "--image", DIGEST,
                "--bootstrap-account", "pursuit-bootstrap@pursuit-kit-test.iam.gserviceaccount.com",
                "--runtime-role", "pursuit_app", "--db-secret", "pursuit-email-db:3"])
        self.assertEqual(code, 0, output)
        self.assertEqual(runner.call_count, 2)
        self.assertIn("hosted.bootstrap", " ".join(runner.call_args_list[0].args[0]))

        with patch.object(rollback, "run_checked") as runner:
            code, output = self.run_script(rollback, self.common_args() + [
                "--apply", "--previous-revision", "pursuit-kit-email-00001-abc"])
        self.assertEqual(code, 0, output)
        self.assertEqual(runner.call_count, 1)
        self.assertIn("pursuit-kit-email-00001-abc=100", runner.call_args.args[0])

        def fake_docker_run(command, *args, **kwargs):
            if command[0] == "docker":
                return SimpleNamespace(stdout="sha256:" + "b" * 64, returncode=0)
            return real_run(command, *args, **kwargs)

        with patch.object(build, "git_dirty", return_value=False), \
                patch.object(build, "run_checked") as runner, patch.object(
                build.subprocess, "run", side_effect=fake_docker_run):
            code, output = self.run_script(build, self.common_args() + ["--apply"])
        self.assertEqual(code, 0, output)
        self.assertEqual(runner.call_count, 1)
        self.assertIn("sha256:" + "b" * 64, output)

        with patch.object(preflight, "git_dirty", return_value=False), \
                patch.object(preflight.shutil, "which", return_value="/usr/bin/tool"):
            code, output = self.run_script(preflight, self.common_args() + [
                "--apply", "--nonsecret-env", str(self.env_file), "--image", DIGEST])
        self.assertEqual(code, 0, output)
        self.assertIn("APPLY [email-staging] preflight", output)
        with patch.object(preflight, "git_dirty", return_value=True):
            code, output = self.run_script(preflight, self.common_args() + [
                "--apply", "--nonsecret-env", str(self.env_file), "--image", DIGEST])
        self.assertEqual(code, 2, output)
        self.assertIn("clean Git working tree", output)

        response_map = {
            "/health": (200, {"Cache-Control": "no-store"}, b'{"status":"alive"}'),
            "/ready": (200, {"Cache-Control": "no-store"}, b'{"status":"ready"}'),
            "/.well-known/oauth-authorization-server": (200, {}, (
                '{"issuer":"' + ORIGIN + '","authorization_endpoint":"' + ORIGIN +
                '/authorize","token_endpoint":"' + ORIGIN + '/token","registration_endpoint":"' +
                ORIGIN + '/register"}').encode()),
            "/.well-known/oauth-protected-resource": (200, {}, (
                '{"resource":"' + ORIGIN + '/mcp","authorization_servers":["' + ORIGIN + '"]}').encode()),
            "/.well-known/oauth-protected-resource/mcp": (200, {}, (
                '{"resource":"' + ORIGIN + '/mcp","authorization_servers":["' + ORIGIN + '"]}').encode()),
        }
        seen_headers = []

        def fake_request(url, *, method="GET", body=None, headers=None, timeout=10):
            path = url[len(ORIGIN):]
            seen_headers.append((path, dict(headers or {})))
            if path == "/mcp":
                authorization = (headers or {}).get("Authorization", "")
                if authorization == "Bearer valid-synthetic-token":
                    return 200, {}, b'{"result":{"tools":[]}}'
                return 401, {"WWW-Authenticate": 'Bearer resource_metadata="x"'}, b""
            if path == "/ready" and (headers or {}).get("Origin") == GUIDE:
                return 200, {"Cache-Control": "no-store", "Access-Control-Allow-Origin": GUIDE,
                             "Vary": "Origin"}, b'{"status":"ready"}'
            if path == "/ready" and (headers or {}).get("Origin"):
                return 200, {"Cache-Control": "no-store", "Vary": "Origin"}, b'{"status":"ready"}'
            return response_map[path]

        with patch.object(smoke, "request", side_effect=fake_request), patch.dict(
                os.environ, {"SYNTHETIC_SMOKE_TOKEN": "valid-synthetic-token"}):
            code, output = self.run_script(smoke, self.common_args() + [
                "--apply", "--guide-origin", GUIDE,
                "--bearer-token-env", "SYNTHETIC_SMOKE_TOKEN"])
        self.assertEqual(code, 0, output)
        self.assertIn("Smoke checks passed for " + ORIGIN, output)
        self.assertNotIn("valid-synthetic-token", output)
        self.assertTrue(any(headers.get("Origin") == GUIDE for _, headers in seen_headers))

    def test_private_smoke_keeps_the_app_authorization_header(self):
        seen = []

        def fake_request(url, *, method="GET", body=None, headers=None, timeout=10):
            seen.append(dict(headers or {}))
            return 503, {}, b"{}"

        args = self.common_args() + ["--apply", "--identity-token-env", "SYNTHETIC_IDENTITY"]
        with patch.object(smoke, "request", side_effect=fake_request), patch.dict(
                os.environ, {"SYNTHETIC_IDENTITY": "synthetic-identity"}):
            code, output = self.run_script(smoke, args)
        self.assertEqual(code, 2, output)
        self.assertEqual(seen, [{"X-Serverless-Authorization": "Bearer synthetic-identity"}])
        self.assertNotIn("synthetic-identity", output)
        with patch.dict(os.environ):
            os.environ.pop("SYNTHETIC_IDENTITY", None)
            code, output = self.run_script(smoke, args)
        self.assertEqual(code, 2, output)
        self.assertIn("identity token environment variable is not set", output)

    def test_push_reports_only_the_registry_digest(self):
        repository = "asia-south1-docker.pkg.dev/pursuit-kit-test/pursuit/pursuit-kit"
        args = self.common_args() + ["--push", repository]
        with patch.object(build, "run_checked") as runner:
            code, output = self.run_script(build, args)
        self.assertEqual(code, 0, output)
        self.assertIn("docker push " + repository, output)
        runner.assert_not_called()
        for bad in (repository + ":latest", repository.replace("pursuit-kit-test", "other-project"),
                    repository.replace("asia-south1", "asia-south2")):
            code, output = self.run_script(build, self.common_args() + ["--push", bad])
            self.assertEqual(code, 2, output)

        real_run = subprocess.run

        def inspect(result):
            return lambda command, *args, **kwargs: (
                SimpleNamespace(stdout=result, returncode=0) if command[0] == "docker"
                else real_run(command, *args, **kwargs))

        digest = repository + "@sha256:" + "b" * 64
        for result, expected in ((digest + "\n", 0), ("\n", 2)):
            with patch.object(build, "git_dirty", return_value=False), \
                    patch.object(build, "run_checked") as runner, \
                    patch.object(build.subprocess, "run", side_effect=inspect(result)):
                code, output = self.run_script(build, args + ["--apply"])
            self.assertEqual(code, expected, output)
            self.assertEqual([call.args[0][1] for call in runner.call_args_list], ["tag", "push"])
        self.assertNotIn("Release image", output)

    def test_only_indian_regions_are_accepted(self):
        for region, expected in (("asia-south1", 0), ("asia-south2", 0), ("us-east1", 2),
                                 ("asia-southeast1", 2), ("northamerica-northeast1", 2)):
            with self.subTest(region=region):
                code, output = self.run_script(rollback, self.common_args(region=region))
                self.assertEqual(code, expected, output)
        self.assertIn("Indian region", output)

    def test_failed_cloud_commands_report_an_error(self):
        failure = subprocess.CalledProcessError(1, ["gcloud"])
        with patch.object(rollback, "run_checked", side_effect=failure):
            code, output = self.run_script(rollback, self.common_args() + [
                "--apply", "--previous-revision", "pursuit-kit-email-00001-abc"])
        self.assertEqual(code, 2, output)
        with patch.object(bootstrap, "run_checked", side_effect=failure):
            code, output = self.run_script(bootstrap, self.common_args() + [
                "--apply", "--image", DIGEST, "--runtime-role", "pursuit_app",
                "--db-secret", "pursuit-email-db-admin:1",
                "--bootstrap-account", "pursuit-bootstrap@pursuit-kit-test.iam.gserviceaccount.com"])
        self.assertEqual(code, 2, output)

    def test_ci_workflow_preserves_check_names_and_runs_local_checks_only(self):
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        for required in ("name: Lint, types, tests and build", "name: Regression gate",
                         "postgres:16-alpine", "POSTGRES_TEST_URL", "check_guide.py",
                         "tests.integration.test_guide", "smoke_container.py",
                         "docker build --platform linux/amd64"):
            self.assertIn(required, workflow)
        self.assertNotIn("gcloud", workflow)
        self.assertNotIn("--apply", workflow)
        self.assertNotIn("docker push", workflow)


if __name__ == "__main__":
    unittest.main()
