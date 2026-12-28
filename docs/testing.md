# MVP verification

The tests use synthetic profiles and job posts. They simulate OpenCode Go and external job sites so that the suite does not depend on a subscription, the network, or personal career data. Browser tests drive the real local server in Chromium. The PDF tests inspect the browser's exported PDF.

| Criterion | What must work |
| --- | --- |
| AC01 | Save a profile, generate a draft, check its evidence, approve it, reopen it from History, and export a PDF. |
| AC02 | Accept pasted descriptions, public HTTPS job links, and uploaded documents. A selected reference is optional and guides style. |
| AC03 | An unsupported number blocks export and identifies the cited note. A verified correction can be saved from that note and used in a new draft. |
| AC04 | Keep professional experience and projects when the evidence exists. Sort roles newest first and retain saved project titles, repository links, and website links. |
| AC05 | Preserve history when editing the profile. Require confirmation before losing a major section and refuse a stale editor save. |
| AC06 | Keep Career profile on its own page and Settings in a dialog. Protect local requests, test the saved key without exposing it, and keep it out of app responses. |
| AC07 | Export a real PDF up to two Letter pages, keep the approved content and its links, and block oversized output instead of cutting content. |
| AC08 | Reuse relevant wording from approved History and owner-marked references. Reconstruct wrapped bullets, confirm their notes, retain verified bullets from a mixed response, and prevent approval or PDF export while proposals remain unresolved. |
| AC09 | Preview quoted job requirements and direct, related, or missing evidence locally. Draft from the same match and link used notes to the relevant requirement. |
| AC10 | Apply and retain requirement comments and actions, assemble Skills and Education directly from the career profile, and focus a plain-language error summary when drafting fails. |
| AC11 | Edit, shorten, remove, restore, and repair individual bullets. Prevent stale revisions from overwriting or approving a draft, keep approved copies intact, and export the exact saved active wording. |
| AC12 | Import an external draft without a provider key and export the approved Word version. |
| AC13 | Compare sources, persist decisions, edit facts, refresh client evidence and block stale approvals until the original evidence is restored or the draft is updated. |

Change the criteria intentionally when the product requirements change. Fix the implementation when it regresses. A skipped or unstarted criterion reports **Not run**.

## Run on your machine

Unit tests use the standard library. They exercise the Python application functions, storage, request handling, and the reporting code. The browser checks exercise the front-end controls in real workflows and need the test-only requirements.

```sh
python3 -m unittest discover -s tests/unit -v
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python -m scripts.acceptance sanity
python -m scripts.acceptance regression
```

The regression command writes `test-results/acceptance.json` with one verdict per criterion. On Linux, use `python -m playwright install --with-deps chromium` if your machine needs browser libraries.

## Hosted and MCP verification

Install both sets of dependencies in the activated environment for full discovery. The hosted browser test uses Chromium and an in-process test server. Stdio tests launch the adapter in a separate process with temporary profile data.

```sh
python -m pip install -r requirements-test.txt -r requirements-hosted.txt
python -m playwright install chromium
python -m unittest tests.hosted.test_local_mcp -v
python -m unittest tests.hosted.test_paid_workspace -v
python -m unittest discover -s tests -t .
```

The local test exercises OpenCode, Codex and Claude Code labels, checks seven tools, reconciles an import, saves a draft and checks for zero provider calls. The hosted suite substitutes identity and billing calls. Use [deployment checks](reference.md#operations) for the real providers. For browser regressions, check a same-origin POST succeeds and cross-origin and null-origin submissions fail. Exercise email confirmation and private recovery with a second browser.

## Desktop onboarding

Run `python -m unittest tests.hosted.test_desktop` with the hosted dependencies to exercise signup, cross-client grants, factor checks, recovery, revocation and link validation using synthetic identities. To exercise the offscreen desktop UI install `requirements-harness.txt` too. Verify the real confirmation email, authenticator and Keychain grant privately on a Mac. Keep credentials and screenshots of QR codes out of issue reports.

## Required checks and ongoing regression

Main already requires **Lint, types, tests and build** and **Regression gate**. Those existing check names now run the unit suite and the sanity integration suite, respectively. The sanity job has a ten-minute timeout, including the browser install. The full **MVP regression** workflow runs after changes land on `main`, on a daily schedule, and on demand. Its result does not gate pull requests. Look in the run summary and the `mvp-acceptance` artifact for each criterion's result.

## GitHub Projects setup

A repository workflow token cannot update a user-owned GitHub Project. Once, as the project owner:

1. Create or choose a personal GitHub Project for Pursuit Kit. Copy its number from its URL, for example `/users/your-name/projects/5` means project `5`.
2. In this repository's **Settings → Secrets and variables → Actions → Variables**, add `MVP_PROJECT_NUMBER`. Add `MVP_PROJECT_OWNER` only if the project owner differs from the repository owner.
3. Create a classic GitHub PAT with `project` and `repo` scopes as documented for user Projects. Save it in **Settings → Secrets and variables → Actions → Secrets** as `MVP_PROJECT_TOKEN`. Enter it directly in GitHub.
4. After the workflow is on `main`, go to **Actions → MVP regression → Run workflow** and choose `main`. Check that the project shows one `Pursuit Kit AC…` card per criterion and expose the **Pursuit Kit regression** column in the view if necessary.

Before the first run, check Project settings for the single-select field **Pursuit Kit regression**. If absent, create it with **Passed** (green), **Failed** (red) and **Not run** (gray). A missing field can cause the FindProject query to fail with an apparent access error before the publisher reaches its field creation code. Check the field before rotating credentials. The publisher creates draft cards on the first run and updates them with the verdict and a link to the latest run. It does not change the board's workflow Status field. An unconfigured or unauthorized project write is reported as a failure in the publish job. The Actions summary remains available. A manual run on a feature branch reports in Actions without overwriting the status for `main`.

If **Update the project from main** fails, check the operation and reason in its log:

- **Token rejected.** Check the token has not expired or been revoked. Save a valid token under the repository Actions secret `MVP_PROJECT_TOKEN`, then start a new run.
- **Project write scope required.** Use a classic token with the `project` scope. `read:project` alone cannot create or update cards.
- **Project access denied or Project missing.** Confirm that the account that created the token can edit the personal Project. Check the username and number in the Project URL against the configured values.
- **GraphQL operation rejected.** Record the operation name and link to the run when reporting the problem. The workflow leaves raw GitHub responses out of its logs.

[GitHub's guide to automating Projects from Actions](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/automating-projects-using-actions)
