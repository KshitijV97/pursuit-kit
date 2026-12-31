# Cloud Run release scripts

Operator tools for the migration described in
[the Cloud Run plan](../../docs/plans/cloud-run-migration.md). The live service
remains on Render until the M6 and M7 runbooks are approved and completed.

## Safety rules

- Every script requires one explicit `--environment` label.
- Without `--apply`, every script is a **dry run**. Dry runs print only
  nonsecret resource names, reviewed references and intended commands. They do
  not call `gcloud`, Docker, the network or any cloud API.
- `--apply` requires the reviewed target (`--project`, `--region`,
  `--service`, `--mode`, `--sha`, `--expected-origin`) and complete tool inputs.
  Git SHA mismatches, origin mismatches, mode mismatches, mutable image tags and
  unpinned secret versions fail closed before any command runs.
- Never put secret values in arguments, environment YAML, shell history or Git.
  Only pinned Secret Manager references such as `pursuit-email-db:3` appear in
  commands.
- Ordinary unit tests and pull requests never run `--apply` and need no cloud
  access. Keep cold-start measurement and live checks outside blocking tests.

## Files

| Script | Purpose |
| --- | --- |
| `preflight.py` | Validate local inputs, Dockerfile pin, `.dockerignore`, environment file and tool availability |
| `infra/` | OpenTofu configuration for the registry, identities, empty secrets, log exclusion and budget alert. See [the setup guide](m6-setup.md). |
| `build.py` | Build the `linux/amd64` image locally. After the container smoke check, `--push` publishes it and prints the registry digest to deploy. |
| `bootstrap.py` | Plan/run the one-time isolated `python -m hosted.bootstrap` Cloud Run job |
| `release.py` | Plan/run the serverless service deploy with pinned secrets and nonsecret env YAML |
| `smoke.py` | External HTTPS smoke checks for health, readiness, discovery, MCP challenge and optional CORS/bearer checks. `--identity-token-env` checks a service that is still private. |
| `rollback.py` | Same-origin traffic rollback to a known-good revision |
| `m6-setup.md` | One-time Google Cloud setup for the pilot |
| `m6-email-pilot.md` | Isolated email pilot runbook |
| `m7-google-cutover.md` | Existing Google workspace cutover and rollback runbook |

## Where data lives

Hosted data must stay in India.

| Part | Location | How |
| --- | --- | --- |
| Web service, schema job and images | Mumbai | The scripts and [`infra/`](infra/variables.tf) refuse regions outside India |
| Secret values | Mumbai | Replicated to that region only |
| App logs | Mumbai | A regional log bucket. Request URLs are not stored. |
| Accounts, resumes and sign-ins | Mumbai | Create Supabase projects in **South Asia (Mumbai)**, `ap-south-1`. The region [cannot be changed later](https://supabase.com/docs/guides/platform/regions). |
| Confirmation emails | Depends on the sender | Choose an email provider with an Indian region |

Three things cannot be limited to India:

- **Setup guide:** Cloudflare Pages serves it worldwide. It has no accounts or user data.
- **Google's admin audit logs:** Google keeps these in a [global bucket](https://docs.cloud.google.com/logging/docs/regionalized-logs). They record changes to the project, not resumes.
- **The current Render service:** Render has [no Indian region](https://render.com/docs/regions). It stays outside India until the [M7 cutover](m7-google-cutover.md).

AI clients also process what a user sends them under their own terms.

## Non-secret environment file

Create a reviewed YAML file outside Git for each service. Only these keys are
accepted:

```yaml
PUBLIC_URL: https://YOUR-EMAIL-SERVICE.run.app
SUPABASE_URL: https://YOUR-PROJECT.supabase.co
GUIDE_ORIGIN: https://YOUR-GUIDE.pages.dev
SCHEMA_MODE: verify
PURSUIT_PUBLIC_SIGNUP: "true"
INLINE_CONNECT_LOGIN: "true"
PUBLIC_SUPPORT_EMAIL: support@example.test
```

Use exactly one mode flag: `PURSUIT_PUBLIC_SIGNUP: "true"` for an email
service or `PURSUIT_PUBLIC_GOOGLE: "true"` for a Google service. `PUBLIC_URL`
must equal `--expected-origin`, and `SCHEMA_MODE` must be `verify`. Secret keys
(`DATABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `HOSTED_COOKIE_KEY`, service-role
keys, Stripe, owner and provider keys) are rejected here and belong only in
Secret Manager.

## Identity and secret separation

- **Bootstrap identity:** DDL provisioner only, with its own secret
  (`pursuit-email-db-admin`) that the runtime identity cannot read. Use it once with
  `bootstrap.py`; grant DDL to no runtime identity.
- **Runtime identity:** least-privilege Cloud Run service account with secret
  access only for this service's three pinned Secret Manager references and a
  database role that has no `CREATE` privilege.
- **Build identity/path:** local `--platform linux/amd64` build is preferred to
  avoid Cloud Build charges. Push the reviewed digest to Artifact Registry under
  the chosen retention policy. Use workload identity federation for future CI
  releases; never commit service-account JSON.
- **Secret versions:** pin numeric versions for `DATABASE_URL`,
  `SUPABASE_PUBLISHABLE_KEY` and `HOSTED_COOKIE_KEY`. Keep the same cookie key
  across revisions of one deployment. Record the version numbers in the release
  record.

## Starting settings

| Setting | Value |
| --- | --- |
| Process | One Uvicorn worker on `0.0.0.0:$PORT`, request-based billing, CPU throttled while idle |
| Resources | 1 vCPU, 512 MiB, concurrency 4, request timeout 120s |
| Autoscaling | Minimum 0, maximum 2 per service; include revision overlap in the DB budget |
| Database | Runtime pool 2 + overflow 1, pool wait 3s, connect timeout 5s. Two instances × 3 = 6 connections per revision; two overlapping revisions = 12 before headroom |
| Region | `asia-south1` (Mumbai). `asia-south2` (Delhi) also works but costs more. The scripts and OpenTofu refuse every other region. |
| Public access | Unauthenticated transport on the web service only; app auth protects routes and MCP. No IAM login page in front of OAuth |

## Dry-run examples

```sh
SHA="$(git rev-parse HEAD)"
python deploy/cloud-run/preflight.py \
  --environment email-staging --project YOUR-PROJECT \
  --region asia-south1 --service pursuit-kit-email --mode email \
  --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app \
  --nonsecret-env /secure/reviewed-email-env.yaml \
  --image asia-south1-docker.pkg.dev/YOUR-PROJECT/pursuit/pursuit-kit@sha256:REPLACE_WITH_64_HEX

python deploy/cloud-run/build.py --environment email-staging \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app

python deploy/cloud-run/bootstrap.py --environment email-staging \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app \
  --image asia-south1-docker.pkg.dev/YOUR-PROJECT/pursuit/pursuit-kit@sha256:REPLACE_WITH_64_HEX \
  --bootstrap-account pursuit-bootstrap@YOUR-PROJECT.iam.gserviceaccount.com \
  --runtime-role pursuit_app --db-secret pursuit-email-db-admin:1

python deploy/cloud-run/release.py --environment email-staging \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app \
  --image asia-south1-docker.pkg.dev/YOUR-PROJECT/pursuit/pursuit-kit@sha256:REPLACE_WITH_64_HEX \
  --nonsecret-env /secure/reviewed-email-env.yaml \
  --runtime-account pursuit-runtime@YOUR-PROJECT.iam.gserviceaccount.com \
  --db-secret pursuit-email-db:3 --supabase-secret pursuit-email-supabase:2 \
  --cookie-secret pursuit-email-cookie:4

python deploy/cloud-run/smoke.py --environment email-staging \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app \
  --guide-origin https://YOUR-GUIDE.pages.dev

python deploy/cloud-run/rollback.py --environment email-staging \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin https://YOUR-EMAIL-SERVICE.run.app \
  --previous-revision pursuit-kit-email-00001-abc
```

To publish a smoke-tested image, repeat the `build.py` command with
`--push "$(tofu -chdir=deploy/cloud-run/infra output -raw image_repository)"`.

Add `--apply` only after every operator gate passes and the dry-run output is
reviewed. Confirm flag spellings against the installed `gcloud` before apply.
Use `--phase initial` for the first private rollout and `--phase update` for
later releases; never reapply an initial private IAM policy to an already-public
service. After an initial private deploy, run an authenticated infrastructure
smoke, verify the public endpoint only with approval, then grant public
invocation.

## First-deploy origin discovery

Reserve the Pages origin `P` before users rely on it. Cloud Run's
[predictable URL](https://docs.cloud.google.com/run/docs/triggering/https-request)
is `https://SERVICE-PROJECT_NUMBER.REGION.run.app`, so `tofu output email_origin`
gives `E` before anything is deployed. After the private deploy, check that it
is listed for the service:

```sh
gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" \
  --format 'value(metadata.annotations["run.googleapis.com/urls"])'
```

Cloud Run also assigns a second, random hostname. The app rejects it, because it
only accepts the host in `PUBLIC_URL`. Confirm HTTPS, region and hostname. Set that exact origin as `PUBLIC_URL` and
`--expected-origin` for the real revision. Never register a tagged revision URL
as the production issuer. Set the Cloudflare Pages production origin as
`GUIDE_ORIGIN` before allowing its readiness check.

## Privacy, logs and cost controls

- Managed Cloud Run request logs can contain URLs with OAuth codes, handles,
  reset tickets and five-minute download capabilities. Before real users,
  inspect Cloud Run request logging, sink exclusions, Error Reporting, platform
  access and retention. Exclude sensitive request logs from all applicable
  sinks, including exported sinks, before storage. A sink exclusion does not
  prevent initial provider processing; if that cannot be tolerated, stop and
  redesign before launch.
- Health routes are `/health` and `/ready`. Cloud Run
  [reserves some paths ending in `z`](https://docs.cloud.google.com/run/docs/known-issues),
  so never rename them to `/healthz` or `/readyz`.
- The app emits allowlisted structured events only: operation, status class,
  latency bucket, revision and random correlation ID. It does not log paths,
  queries, cookies, Authorization headers, form fields, profile data, emails,
  provider responses, proposal text, raw exception dumps or user identifiers.
  HTTPX, HTTPCore, MCP and framework loggers are restricted. For an unhandled
  exception, the server log keeps only its type and code location. Synthetic canary
  tests cover success, timeout and error paths.
- Configure billing budgets and alerts but do not treat an alert or instance
  limit as a spending cap. Record allowances, current consumption, region, tax
  and overage behavior before choosing Track B. No custom domain, warm
  instance, keep-alive schedule, paid email plan, paid WAF, load balancer, NAT
  or always-on proxy is assumed.
- Measure readiness traffic, auth failures, throttles, p95 latency, 5xx,
  database connection pressure, memory, SMTP volume and billing. Rate-limit
  signup, resend, recovery and registration at shared enforcement points
  (Supabase Auth rate limits and platform limits); in-memory counters do not
  work across replicas. Keep anonymous GETs cheap.
- Supabase custom SMTP needs a verified sender, SPF/DKIM and low initial
  limits. Disable link rewriting that breaks the Mac harness callback parser.

## Related runbooks

- [M6 — Google Cloud setup](m6-setup.md)
- [M6 — isolated email pilot](m6-email-pilot.md)
- [M7 — Google cutover and rollback](m7-google-cutover.md)
