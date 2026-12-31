"""Shared validation and dry-run helpers for Cloud Run operator scripts.

Every script chooses one environment explicitly with --environment and defaults
to a dry run. --apply requires the target project, region, service, mode, Git
SHA and expected origin. Dry runs never call gcloud, Docker or the network.
"""
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENT = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
# Hosted data stays in India: Mumbai or Delhi. infra/variables.tf has the same rule.
REGION = re.compile(r"asia-south[12]")
SERVICE = re.compile(r"[a-z][a-z0-9-]{0,48}")
SHA = re.compile(r"[0-9a-f]{40}")
SECRET_REF = re.compile(r"[a-z][a-z0-9-]{0,62}:[0-9]{1,10}")
IMAGE_DIGEST = re.compile(r"[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}")
REPOSITORY = re.compile(r"(?P<region>[a-z]+-[a-z]+[0-9]+)-docker\.pkg\.dev/(?P<project>[a-z][a-z0-9-]{4,28}[a-z0-9])"
                        r"/[a-z][a-z0-9-]{0,62}/[a-z0-9][a-z0-9-]{0,62}")
REVISION = re.compile(r"[a-z][a-z0-9-]{0,62}")
ACCOUNT = re.compile(r"[a-z][a-z0-9-]{4,28}@[a-z][a-z0-9-]{4,28}\.iam\.gserviceaccount\.com")
ROLE = re.compile(r"[a-z_][a-z0-9_]{0,62}")
ALLOWED_ENV = {
    "PUBLIC_URL", "SUPABASE_URL", "GUIDE_ORIGIN", "SCHEMA_MODE", "PUBLIC_SUPPORT_EMAIL",
    "PURSUIT_PUBLIC_SIGNUP", "PURSUIT_PUBLIC_GOOGLE", "INLINE_CONNECT_LOGIN",
    "RECOVERY_EMAIL_ENABLED", "CLAUDE_REDIRECT_URI", "CHATGPT_REDIRECT_URI",
    "GEMINI_REDIRECT_URI", "OPENCODE_REDIRECT_URI", "CODEX_CALLBACK_PORT",
    "CLAUDE_CODE_CALLBACK_PORT",
}
SECRET_KEYS = {
    "DATABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "HOSTED_COOKIE_KEY",
    "SUPABASE_SERVICE_ROLE_KEY", "STRIPE_TEST_SECRET_KEY", "STRIPE_TEST_PRICE_ID",
    "STRIPE_TEST_WEBHOOK_SECRET", "PURSUIT_OWNER_ID", "PURSUIT_OWNER_EMAIL",
    "OPENCODE_GO_API_KEY",
}


class ReleaseError(ValueError):
    pass


def require(value, label, pattern, message=None):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ReleaseError(message or f"Invalid or missing {label}.")
    return value


def validate_environment(value):
    return require(value, "environment", ENVIRONMENT,
                   "Set --environment to one explicit lowercase environment label.")


def validate_origin(value, label="expected origin"):
    if not isinstance(value, str) or not value or value != value.strip() or value.endswith("/"):
        raise ReleaseError(f"{label} must be an HTTPS origin without a trailing slash.")
    if any(char.isspace() for char in value):
        raise ReleaseError(f"{label} cannot contain whitespace.")
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.path or parts.query or parts.fragment or parts.port is not None):
        raise ReleaseError(f"{label} must be an HTTPS origin with no credentials, path, query or port.")
    return value


def validate_sha(value, *, check_git=True):
    require(value, "Git SHA", SHA, "Set --sha to the full 40-character Git commit SHA.")
    if check_git:
        head = git_head()
        if head != value:
            raise ReleaseError(f"Git SHA mismatch: checkout is {head}, requested {value}.")
    return value


def git_head():
    result = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ReleaseError("Could not read the current Git commit.")
    return result.stdout.strip()


def git_dirty():
    result = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ReleaseError("Could not read Git working tree status.")
    return bool(result.stdout.strip())


def validate_mode(value):
    if value not in ("email", "google"):
        raise ReleaseError("Set --mode to email or google.")
    return value


def validate_secret_ref(value, label):
    require(value, label, SECRET_REF,
            f"{label} must be a secret name with a pinned numeric version, such as pursuit-email-db:3.")
    version = value.rsplit(":", 1)[1]
    if int(version) < 1:
        raise ReleaseError(f"{label} must use a numeric version of 1 or later.")
    return value


def validate_image_digest(value):
    require(value, "image digest", IMAGE_DIGEST,
            "Use a reviewed image digest: repository@sha256:<64 hex>, never a tag.")
    return value


def validate_repository(value, *, project, region):
    """Accept only this project's Artifact Registry image path, without a tag."""
    match = REPOSITORY.fullmatch(value or "")
    if not match:
        raise ReleaseError("Set --push to REGION-docker.pkg.dev/PROJECT/REPOSITORY/IMAGE without a tag.")
    if match["project"] != project or match["region"] != region:
        raise ReleaseError("The --push repository must be in the target --project and --region.")
    return value


def validate_account(value, label):
    return require(value, label, ACCOUNT, f"Set {label} to a service account email.")


def add_common(parser):
    parser.add_argument("--environment", required=True,
                        help="One explicit reviewed environment label")
    parser.add_argument("--project", default="", help="Google Cloud project ID")
    parser.add_argument("--region", default="", help="Indian Cloud Run region: asia-south1 or asia-south2")
    parser.add_argument("--service", default="", help="Cloud Run service name")
    parser.add_argument("--mode", choices=("email", "google"), default="",
                        help="Service mode; one service per mode")
    parser.add_argument("--sha", default="", help="Full Git SHA for the release")
    parser.add_argument("--expected-origin", default="", help="Reviewed canonical HTTPS origin")
    parser.add_argument("--apply", action="store_true",
                        help="Explicitly apply changes. Omit for a dry run.")
    return parser


def resolve_target(args):
    environment = validate_environment(args.environment)
    values = {
        "project": args.project or None, "region": args.region or None,
        "service": args.service or None, "mode": args.mode or None,
        "sha": args.sha or None, "expected_origin": args.expected_origin or None,
    }
    validators = {
        "project": lambda value: require(value, "project", PROJECT,
                                         "Set --project to a Google Cloud project ID."),
        "region": lambda value: require(value, "region", REGION,
                                        "Set --region to an Indian region: asia-south1 (Mumbai) or asia-south2 (Delhi)."),
        "service": lambda value: require(value, "service", SERVICE,
                                         "Set --service to a Cloud Run service name."),
        "mode": validate_mode,
        "sha": lambda value: validate_sha(value, check_git=True),
        "expected_origin": lambda value: validate_origin(value, "--expected-origin"),
    }
    for key, value in list(values.items()):
        if value is not None:
            values[key] = validators[key](value)
    if args.apply:
        missing = [key for key, value in values.items() if value is None]
        if missing:
            raise ReleaseError("Apply requires --project, --region, --service, --mode, --sha "
                               "and --expected-origin: missing " + ", ".join(missing) + ".")
    return {
        "environment": environment, "apply": bool(args.apply),
        "project": values["project"] or "<project>",
        "region": values["region"] or "<region>",
        "service": values["service"] or "<service>",
        "mode": values["mode"] or "<mode>",
        "sha": values["sha"] or "<sha>",
        "expected_origin": values["expected_origin"] or "<expected-origin>",
        "raw": values,
    }


def parse_env_values(text, *, mode, expected_origin):
    values = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ReleaseError(f"Environment file line {number} must be 'key: value'.")
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"') and value[-1:] == value[:1]:
            value = value[1:-1]
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ReleaseError(f"Environment file line {number} has an invalid key.")
        if key in values:
            raise ReleaseError(f"Environment file repeats {key}.")
        if key in SECRET_KEYS:
            raise ReleaseError(f"{key} is a secret and belongs in Secret Manager, not the environment file.")
        if key not in ALLOWED_ENV:
            raise ReleaseError(f"{key} is not an allowed nonsecret environment setting.")
        values[key] = value
    for required in ("PUBLIC_URL", "SUPABASE_URL", "SCHEMA_MODE"):
        if not values.get(required):
            raise ReleaseError(f"Environment file must set {required}.")
    validate_origin(values["PUBLIC_URL"], "PUBLIC_URL")
    validate_origin(values["SUPABASE_URL"], "SUPABASE_URL")
    if values.get("GUIDE_ORIGIN"):
        validate_origin(values["GUIDE_ORIGIN"], "GUIDE_ORIGIN")
    if expected_origin and values["PUBLIC_URL"] != expected_origin:
        raise ReleaseError(
            f"Origin mismatch: environment PUBLIC_URL {values['PUBLIC_URL']} does not equal "
            f"--expected-origin {expected_origin}.")
    if values["SCHEMA_MODE"] != "verify":
        raise ReleaseError("Environment file must set SCHEMA_MODE: verify.")
    signup = values.get("PURSUIT_PUBLIC_SIGNUP", "false") == "true"
    google = values.get("PURSUIT_PUBLIC_GOOGLE", "false") == "true"
    if mode == "email" and (not signup or google):
        raise ReleaseError("Email mode requires PURSUIT_PUBLIC_SIGNUP: true and Google mode off.")
    if mode == "google" and (not google or signup):
        raise ReleaseError("Google mode requires PURSUIT_PUBLIC_GOOGLE: true and email signup off.")
    if values.get("INLINE_CONNECT_LOGIN") not in (None, "true", "false"):
        raise ReleaseError("INLINE_CONNECT_LOGIN must be true or false when set.")
    return values


def load_env_file(path, *, mode, expected_origin):
    if not path:
        raise ReleaseError("Set --nonsecret-env to a reviewed nonsecret environment YAML file.")
    env_path = Path(path)
    if not env_path.is_file():
        raise ReleaseError("The nonsecret environment file does not exist.")
    return parse_env_values(env_path.read_text(encoding="utf-8"), mode=mode,
                            expected_origin=expected_origin)


def print_plan(title, target, lines):
    state = "APPLY" if target["apply"] else "DRY RUN"
    print(f"{state} [{target['environment']}] {title}")
    for line in lines:
        print(f"  {line}")


def run_checked(command, *, apply, env=None):
    if not apply:
        return None
    return subprocess.run(command, check=True, cwd=ROOT, env=env)
