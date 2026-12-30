# Claude Code handoff: Track B Cloud Run migration

Continue from the local M0–M5 implementation on `feat/cloud-run-onboarding`.
The owner chose **Track B**: static Cloudflare Pages guide plus Cloud Run for
API/auth/MCP, removing Render from the user path. Nothing has been provisioned,
pushed, merged or deployed.

## Read first

Read in this order before changing anything:

1. [`AGENTS.md`](../../AGENTS.md) and [`docs/handoff.md`](../handoff.md)
2. [`docs/plans/cloud-run-migration.md`](cloud-run-migration.md)
3. [`docs/plans/cloud-run-progress.md`](cloud-run-progress.md)
4. [`deploy/cloud-run/README.md`](../../deploy/cloud-run/README.md)
5. [`deploy/cloud-run/m6-email-pilot.md`](../../deploy/cloud-run/m6-email-pilot.md)
   and [`m7-google-cutover.md`](../../deploy/cloud-run/m7-google-cutover.md)

Use synthetic data only. Never read private profiles, local `.env` files, tokens,
clipboard, Keychain or credentials. Never ask for or print secret values in chat.
Do not provision, deploy, send email, spend money, push or merge without explicit
owner approval for that action.

## Git state at handoff

- Branch: `feat/cloud-run-onboarding`, based on `main` at `dc3a966`.
- Local commits before this handoff note:
  - `8a2ae05` baseline onboarding tests and sanitized timing script (M0)
  - `4fe912a` readiness probes and explicit schema bootstrap (M1)
  - `503789b` smoke-tested runtime container (M2)
  - `9b0482c` static connection guide and readiness checks (M3)
  - `fbb790a` inline connect login and first email profile setup (M4a/M4b)
  - `0748811` dry-run Cloud Run tooling, privacy logs and CI checks (M5)
  - `4627303` remaining migration test coverage
- **Not pushed and not merged to `main`.** If Claude Code runs in a different
  checkout or machine, the owner must first push the branch or provide this
  checkout.
- Latest verification on this tree: full suite 230 tests passed with an
  ephemeral PostgreSQL container (`POSTGRES_TEST_URL`), unit 105 passed, Ruff
  clean, docs links clean, acceptance sanity 10 passed, container smoke passed.

## What is already complete locally

- M0 baseline/contracts and `scripts/measure_onboarding.py`.
- M1 `/healthz`, `/readyz`, readiness gate, config validation, explicit
  `hosted/bootstrap.py`, pool bounds and Postgres runtime-role proof.
- M2 pinned `Dockerfile`, allowlisted `.dockerignore`, `scripts/smoke_container.py`.
- M3 static `guide/` source, `scripts/build_guide.py`, `scripts/check_guide.py`,
  CSP/cache `_headers` and Playwright guide checks.
- M4a/M4b `INLINE_CONNECT_LOGIN=false` default, shorter signed-out connect
  flow, public email first-consent profile setup, recovery handle handling and
  cancellable off-UI-thread desktop connection status with one 90-second budget.
- M5 `deploy/cloud-run/` dry-run-first preflight/build/bootstrap/release/smoke/
  rollback scripts, structured allowlisted logging, CI guide/Postgres/container
  checks, M6/M7 runbooks and docs.
- M4c (email OTP experiment) is intentionally deferred. Do not ship it in the
  initial migration.

Do not redo M0–M5 or weaken their tests. Read the progress log for evidence and
known caveats: the local Docker Hub base pull stalled during one rebuild, so an
identical pinned digest from `public.ecr.aws/docker/library/python` was used
locally while `Dockerfile` keeps the official Docker Hub digest pin; CI has not
yet run on a pull request; no live checks have run.

## Next work: M6 Track B pilot

Before running any `--apply` command, stop and get operator confirmation for the
M6 gate. Claude Code may prepare local files and dry runs, but the following are
human/operator inputs:

- Billing approval and budget alert setup, chosen Google Cloud project and region,
  tax/data-residency decision, Cloudflare Pages account/domain origin `P`, and
  confirmation of free-allowance/current-usage numbers with sources and dates.
- An available Supabase Free project slot for the **separate** email project,
  project URL/ref, database roles (provisioner vs least-privilege runtime), and
  secret version numbers (names only in chat/Git).
- Verified SMTP sender, SPF/DKIM, initial rate limits and two controlled test
  inboxes at different domains.
- Confirmed release SHA and image digest, approval for temporary public exposure
  at the appropriate gate, and Cloud Run log sink/retention review before real
  users.

Recommended continuation:

1. Optional but useful: review `git diff origin/main...HEAD` against the plan
   (session 05 review: issuer isolation, logs, costs, fallback, rollback) and
   report any gaps before M6. Fix regressions locally and rerun checks.
2. Ask the owner for the M6 operator gate values/approvals above. Update
   `docs/plans/cloud-run-progress.md` as each stage moves from implemented
   locally to verified in staging to live; never infer live results from mocks.
3. Follow `deploy/cloud-run/m6-email-pilot.md` in order:
   - Reserve stable `E` with a private, secret-free placeholder service; record
     the exact reviewed origin. Reserve Pages origin `P`.
   - Configure the isolated Supabase email project, SMTP, MFA/TOTP, confirmed
     email and URL/redirect settings. Keep signups off until the gate opens.
   - Build the guide with only verified destinations, run `check_guide.py`, and
     deploy Pages only when approved.
   - Prepare reviewed nonsecret env YAML outside Git; create pinned secrets;
     run dry-run preflight, build local `linux/amd64` image, run
     `smoke_container.py`, bootstrap once with the provisioner role, then issue
     the private initial release only with explicit approval.
   - Run `smoke.py` and the two-account isolation/flow/export/timing checks,
     including the real Mac harness separately. Record sanitized measurements
     and cost estimates. Publish `E` on Pages only after checks pass.
4. Only after M6 passes and the owner approves M7, follow
   `deploy/cloud-run/m7-google-cutover.md` (freeze, approved connector-state
   isolation in one transaction, switch to `G`, reconnect, 48h observe,
   same-origin rollback path). Keep the existing Render service suspended for
   rollback coverage until sign-off.

## Operator command reminders

Run scripts from the repository root. Dry run is the default; add `--apply`
only after the owner approves that exact target and step. Never put secrets in
arguments, env YAML, shell history or Git; only pinned references such as
`pursuit-email-db:3` appear in commands.

```sh
SHA="$(git rev-parse HEAD)"
python deploy/cloud-run/preflight.py --environment email-staging \
  --project YOUR-PROJECT --region YOUR-REGION --service pursuit-kit-email \
  --mode email --sha "$SHA" --expected-origin "$E" \
  --nonsecret-env /secure/reviewed-email-env.yaml --image "$IMAGE_DIGEST"
```

See `deploy/cloud-run/README.md` for every script and dry-run example.
