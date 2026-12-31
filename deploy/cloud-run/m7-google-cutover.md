# M7 — Google workspace cutover and rollback runbook

Status: operator runbook. Nothing here has been executed. Do not run any
`--apply` or database invalidation step without explicit operator approval and a
verified restorable backup.

## Critical boundary

`Grant` in `hosted/store.py` stores token digests, owner, client ID and expiry.
It has **no issuer column**; `WorkspaceOAuth.lookup_access` reports the running
service's resource for a recovered grant. A new cookie key alone cannot isolate
OAuth grants. Never let two independent public issuers read the same live
authorization tables. Do not rely on changing the Codex callback alone.

**Preferred first release:** one active issuer (`G`) with an operator-approved
invalidation of old connector state. Preserve the existing Google Supabase
Auth project, `pk_accounts`, `pk_runs`, review history, user UUIDs and all
unrelated tables. The email pilot stays independent.

If grant invalidation or downtime is unacceptable, stop before freezing and
design an additive issuer-scoped authorization schema with backfill,
issuer-bound lookup and revocation on both backends as a separate change.

## Prepare (before any user disruption)

- [ ] Check the existing Google Supabase project's region. Hosted data
      [must stay in India](README.md#where-data-lives). If it is not **South Asia
      (Mumbai)**, stop. Supabase cannot change a project's region, so the data and
      sign-ins must first move to a new Mumbai project. This runbook assumes the
      same project is kept and does not cover that move.
- [ ] Test the Google build with synthetic data in an isolated test environment.
      Verify Google login rules, dynamic loopback DCR, consent, exports and Mac
      harness compatibility. No staging process may point at production.
- [ ] Record old image/digest, environment/config secret version references,
      Supabase redirect allowlist, Site URL, release SHA and aggregate counts
      (accounts, runs, grants, clients, authorizations) without exporting
      private content.
- [ ] Verify a restorable backup in an authorized secure location. Never
      overwrite newer career data with a pre-cutover backup.
- [ ] Confirm Google OAuth provider callback remains
      `https://PROJECT.supabase.co/auth/v1/callback` if the Supabase project is
      preserved; the app callback becomes `G+/auth/google/callback`.
- [ ] Confirm maintenance window, user notice and approvals. Prepare new
      per-origin cookie key and reviewed `G` environment YAML.
- [ ] Prepare Cloud Run private placeholder/deploy target and Pages guide update.

## Freeze

1. Warn users that reconnect is required. Remove the old join link temporarily.
2. Stop Render auto-deploy and suspend or block old API traffic. Wait for
   requests to drain openly or via operator check.
3. Verify the old host cannot issue, exchange or refresh credentials. Removing a
   link alone is insufficient.

## Isolate (explicit approval; maintenance lock in one transaction)

Dry-run counts first. Use the provisioner/admin connection with a maintenance
lock; abort on unexpected schema or row-count changes. Target only, in order:

1. `pursuit_private.pk_oauth_authorizations` (pending requests/codes)
2. `pursuit_private.pk_oauth_grants` (token digests/grants)
3. `pursuit_private.pk_oauth_clients` (only after checking foreign keys)

Never use cascading delete. Preserve `pk_accounts`, `pk_runs`, `pk_registration`
and every unrelated table. Verify counts before/after: account, resume and
review ownership counts unchanged; old pending requests/codes/grants no longer
work. Record row counts and approval reference, not private content.

## Switch to Google Cloud Run origin G

1. Use the same Google Supabase Auth project. Change Site URL to `G` and
   allowed app redirect to `G + /auth/google/callback`.
2. Set a new per-origin cookie key. Set `PUBLIC_URL=G`, `SCHEMA_MODE=verify`,
   `PURSUIT_PUBLIC_GOOGLE=true`, only Google public mode (no owner/recovery/
   Stripe/email flags), `GUIDE_ORIGIN=P` and tested callbacks in reviewed
   env YAML. Exclude Render URL fallback, service-role, AI provider, Stripe and
   owner settings.
3. Run `bootstrap.py` once with the existing Google project's database using a
   dedicated provisioner role; verify tables and runtime grants; confirm
   `pursuit_private` is absent from Data API and runtime role has no DDL.
4. Deploy the tested image digest with `release.py --phase initial` (or
   `--phase update` on the already-public service), pinned secrets and cookie
   key. Confirm issuer, resource and redirects match `G`; open traffic only
   with approval.
5. Verify no old-host requests. New browser Google login and client consent
   succeed. Re-run the smoke checks with `--expected-origin G --guide-origin P`.

## Reconnect

1. Update the Pages guide, backend-generated plugin archives and published
   examples. Remove each previous client entry/grant and authenticate against
   `G`. Codex callback IDs depend on exact resource URL; Mac vault service name
   includes origin. Explicitly reinstall affected harness registrations.
2. Test each client with `open_workspace`. Verify existing users see the same
   approved revision and notes; no auto-linking or duplicate accounts.
3. Verify Google plugin ZIPs contain only `G` URLs and no stale Render URLs.
   No HTTP redirect from old `/mcp`, `/token`, auth callbacks or signed
   downloads to a new origin; old clients must be reconfigured.

## Observe

Monitor errors, latency, login completion, quota use, isolated accounts and
download behavior for the proposed 48 hours. Keep the old Render service
suspended (not deleted) during rollback coverage. Operator signs off before
decommission. Record sanitized counts and incidents without private content.

## Rollback

### Regression on the same origin

Use `rollback.py` (dry run first) to send traffic to the known-good revision
with compatible pinned secrets. Check service, region and revision before
apply:

```sh
python deploy/cloud-run/rollback.py --environment google-production \
  --project YOUR-PROJECT --region asia-south1 --service pursuit-kit-public \
  --mode google --sha "$SHA" --expected-origin "$G" \
  --previous-revision PREVIOUS_REVISION
```

### Failed hostname move

1. Block the new host first and drain traffic.
2. Repeat the approved connector-state isolation for the abandoned issuer.
3. Restore old Site URL and redirect allowlist; reopen only the original host.
4. Restore Pages guide links, reconnect clients and verify a known profile and
   approved resume. Never restore previously revoked tokens. Never overwrite
   newer career data with a pre-cutover backup.

## Stop immediately and preserve sanitized evidence for

- Any cross-account exposure or unexpected authorization.
- Sensitive logging or a callback mismatch.
- Data mismatch, unexplained spending, repeated client timeouts or readiness
  failures after checking Supabase health.

## Record

| Field | Value |
| --- | --- |
| Date / operator / approval | |
| Old origin, new origin `G`, Pages origin `P` | |
| Release SHA / old and new image digests | |
| Backup verification reference | |
| Pre/post counts (accounts, runs, grants, clients, authorizations) | |
| Isolation transaction approval/result | |
| Client reconnection matrix | |
| 48-hour observation and decommission decision | |
