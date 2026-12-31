# M6 — Isolated email pilot runbook

Status: operator runbook. Nothing here has been executed. Do not run any
`--apply` step without explicit operator approval and a completed gate.

## Operator gate (record date, owner and decision)

- [ ] Chosen track (A or B), billing exposure, Cloud/Cloudflare/Supabase free
      allowances, current consumption, region, tax and overage behavior recorded
      with source links and dates.
- [ ] Isolated Google Cloud project created, with everything in Mumbai
      ([where data lives](README.md#where-data-lives)). Confirm no shared quota
      surprises and Artifact Registry retention/budget notifications configured.
- [ ] Supabase free-project slot available for the **new, separate** email
      project. Never reuse a private or Google project to fit a quota. If no slot
      is available, stop here.
- [ ] Verified SMTP sender, SPF/DKIM, low initial rate limits and two controlled
      inboxes at different domains available. Do not copy confirmation links into
      chat or issues.
- [ ] Release SHA on the approved default branch, expected origin `E` chosen,
      Pages origin `P` reserved, and authorization for temporary public exposure.
- [ ] Keep every existing private and Google project/service untouched.

## 1. Prepare the isolated email project and Pages guide

1. Finish the [Google Cloud setup](m6-setup.md). Record `email_origin` from
   `tofu output` as `E`. Do not use a tagged revision URL.
2. Create the separate Supabase email project in **South Asia (Mumbai)**,
   `ap-south-1`. Record its project ref.
   Use an **ES256 or RS256** signing key. Turn off anonymous sign-in, manual
   identity linking and Supabase's own OAuth server. Keep signups **off** during
   setup.
3. Create the two database logins from the
   [setup guide](m6-setup.md#3-create-the-database-logins): one that creates
   tables and a less-privileged one for the app. Keep `pursuit_private` out of the exposed Data API schemas.
   Do not run `private-signup.sql` and do not remove a private project's
   registration trigger; this new project should have no such trigger. If one
   exists, run `hosted/open-signup.sql` as administrator before opening signup.
4. Use the Supabase **Session pooler** connection string with verified TLS.
   Confirm the CA file inside the image is the expected one. Keep database
   credentials out of arguments and logs.
5. Configure custom SMTP inside Supabase: provider with an Indian region, verified sender, SPF/DKIM, low initial
   limits, and **link rewriting disabled** so the Mac harness can parse callback
   URLs. Enable password recovery only after testing the exact callback and
   revocation path.
6. Prepare the reviewed nonsecret environment YAML with:
   `PUBLIC_URL=E`, `SUPABASE_URL`, `GUIDE_ORIGIN=P`, `SCHEMA_MODE=verify`,
   `PURSUIT_PUBLIC_SIGNUP=true`, optional `INLINE_CONNECT_LOGIN` after testing,
   callback settings and `PUBLIC_SUPPORT_EMAIL`. Keep it outside Git.
7. Create Secret Manager secrets with pinned numeric versions for
   `DATABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and `HOSTED_COOKIE_KEY`, plus the
   separate provisioner login. Record the versions. Use the same cookie key across revisions of this deployment.
8. Build the guide with only verified destinations:

   ```sh
   python scripts/build_guide.py --output dist/guide \
     --guide-origin "$PAGES_ORIGIN" \
     --email-origin "$EMAIL_ORIGIN" \
     --email-auth-origin "$EMAIL_SUPABASE_URL"
   python scripts/check_guide.py --directory dist/guide
   ```

   Do not publish `E` on Pages yet unless this step is explicitly approved for
   setup; keep it out of public links until end-to-end checks pass.

## 2. Build, preflight, bootstrap, private deploy and smoke

1. Run `preflight.py` dry run with the full target and reviewed env file.
   Confirm Git SHA, origin, mode, image digest, secret refs and tool versions.
2. Build locally with `build.py` (`--platform linux/amd64`), run
   `scripts/smoke_container.py --image ...`, then rerun `build.py` with `--push`
   and record the registry digest it prints. The local image ID cannot be deployed. Retain the previous working digest.
3. Run `bootstrap.py` dry run, then once with approval in the isolated job:
   `python -m hosted.bootstrap --runtime-role ...` using the provisioner
   identity. Never run bootstrap during container initialization. Verify tables,
   runtime grants, TLS hostname and that `pursuit_private` is absent from the
   Supabase Data API. Confirm the runtime role cannot create or alter tables.
4. Run `release.py` dry run with `--phase initial`; then apply with approval.
   The initial service is private (`--no-allow-unauthenticated`). Confirm
   `E` is listed for the service. Run the full `smoke.py` while it is private:

   ```sh
   export IDENTITY_TOKEN="$(gcloud auth print-identity-token)"
   python deploy/cloud-run/smoke.py ... --identity-token-env IDENTITY_TOKEN --apply
   ```

   Then open public invocation only with explicit approval and verify the public
   endpoint independently.
5. Run `smoke.py` again without the identity token, with `--guide-origin P`, against `E`: health and readiness JSON
   and `no-store`, authorization-server and both protected-resource discovery
   documents matching `E`, unauthenticated MCP POST returning the application
   401 challenge (not a Cloud Run IAM page), bad bearer token returning the
   challenge, and Pages origin CORS only for exact `P`.
6. Confirm the request log exclusion works, check other sinks, and scan synthetic logs
   for canaries before any real account. Confirm no paths, queries, codes,
   cookies, tokens or profile data leak. Verify budget alerts and billing view.

## 3. Open signup and test with two controlled accounts

Keep new signups disabled until the operator gate enables the pilot.

1. Enable signup in Supabase with confirmed email, password policy, TOTP
   enrollment/challenge, rate limits and disabled anonymous/linking settings.
2. Test a new connection from **Codex**, **Claude Code** and **OpenCode**:
   confirm Pages instructions, fixed ports `19877` / `19878` / `19876`, email
   link, authenticator, explicit consent with client label and exact return
   address, `open_workspace`, and distinct client grants.
3. Connect a second client to the same account and confirm shared workspace
   with separate client names and grants.
4. Test the Mac desktop harness on a real Mac separately from the browser:
   install, connection status/cancel on a cold start, Keychain entry bound to
   origin + client, signup/signin, confirmation link, authenticator, profile,
   consent, reconnect and disconnect.
5. Test the second controlled account at a different domain. Try to open the
   first account's profile, draft, grant and download URL; every attempt must
   fail. A download URL is a short-lived bearer capability: test expiry and
   revocation separately from authenticated owner checks.
6. On the first account, save a synthetic profile, compare sources, submit a
   cited draft, reject an unsupported number, edit, approve, and inspect the
   actual Word and PDF files (layout, fonts, page breaks, links). Verify the
   approved resume and history remain isolated.
7. Test reconnect, browser refresh, OTP expiry, recovery if enabled, client
   denial and disconnect. Simulate two instances by sending sequential requests
   through separate app processes sharing only DB and secrets; confirm no sticky
   session is required. Compare direct MCP cold start against guided start.

## 4. Measure against the verification targets

Record like-for-like region, client version and network conditions. Keep
individual cold samples and counts alongside percentiles; with fewer than 20
cold samples report individual timings and the maximum instead of a p95.
Never use a keep-alive schedule. Targets (proposed, not a guarantee):

- Static guide usable within 2 seconds in 19 of 20 controlled mobile runs with
  the API offline.
- Direct cold start: first useful discovery or MCP 401 within 10 seconds p95
  and inside the shortest measured client timeout; count timeouts as failures.
- Warm path: discovery and readiness p95 under 1 second from the chosen region
  over 50+ samples.
- One fewer internal 303 with inline login on; zero Render pages; zero browser
  prompts with a valid grant.
- Grant: one-use pending/code, no escalation on refresh, old grant rejected
  after rotation/disconnect, duplicate consent denied.
- Isolation: two owners, multiple clients, permission off and on; no
  cross-workspace reads/writes.
- Exports: same approved revision in PDF/DOCX, page breaks/links/fonts correct;
  download expires within five minutes or sooner on revocation.
- Reliability: two processes, cold first request, unavailable DB, missing
  schema, stale tabs, expired links and rate limits all produce actionable
  outcomes without leaked secrets.
- Cost: measured requests/resources extrapolated monthly; free allowances,
  margin, alert thresholds and shutdown owner recorded.

Use `scripts/measure_onboarding.py` with `--origin`, `--scenario` and
`--output`. Remote origins need the exact `--allow-remote` opt-in. Human OAuth
timings use the `oauth` scenario marks only; never save links, headers or
screenshots of codes.

## 5. Publish E on Pages only after checks pass

Update the Pages guide with verified `E` and `P`, run link/header checks, and
verify the live URLs. Keep the existing Google Render service untouched until
M7. To pause or roll back the email pilot independently: remove `E` from the
guide build, disable new signups in Supabase, return traffic to the previous
working revision (or suspend the new service), and preserve the project/data.
Never reuse the email project for Google or private data.

## Record

| Field | Value |
| --- | --- |
| Date / operator | |
| Track, project, region, service, origin | |
| Release SHA / image digest | |
| Secret versions (names only) | |
| Guide/Pages build output | |
| Smoke and two-account isolation result | |
| Cold/warm measurements and counts | |
| Cost estimate and alert thresholds | |
| Rollback decision / owner | |
