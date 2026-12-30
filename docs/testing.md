# Testing

Tests use made-up profiles and postings. They replace OpenCode Go, Supabase, Stripe and job sites with stand-ins, so you need no accounts or keys.

## Run the tests

**Quick check.** Unit tests need no extra packages:

```sh
python3 -m unittest discover -s tests/unit
```

**Everything else.** Install the test packages and a browser once:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-hosted.txt -r requirements-test.txt
.venv/bin/python -m playwright install chromium
```

On Linux, add `--with-deps` to the last command if browser libraries are missing.

| Command | Checks |
| --- | --- |
| `.venv/bin/python -m scripts.acceptance sanity` | The main local browser workflows |
| `.venv/bin/python -m scripts.acceptance regression` | Every criterion below. Saves results in `test-results/acceptance.json`. |
| `.venv/bin/python -m unittest discover -s tests/hosted` | Hosted accounts, MCP, exports, billing and onboarding |
| `.venv/bin/python -m unittest discover -s tests -t .` | All tests |

The desktop window tests are skipped unless you also install `requirements-harness.txt`.

## What runs in CI

```mermaid
flowchart LR
    PR[Pull request] --> U["Lint, types, tests and build"]
    PR --> S["Regression gate"]
    U --> M[Merge to main]
    S --> M
    M --> R[MVP regression]
    T[Daily or manual] --> R
```

| Check | What it does | Blocks merging |
| --- | --- | :---: |
| **Lint, types, tests and build** | Checks Python syntax, then runs the unit and hosted tests. The name is older than its contents: no linter or type checker runs yet. | Yes |
| **Regression gate** | Runs the sanity suite | Yes |
| **MVP regression** | Runs every acceptance criterion and reports each result | No |

Results for each criterion appear in the MVP regression run summary and its `mvp-acceptance` download.

## Acceptance criteria

These define what the local app must always do. A skipped or unstarted criterion reports **Not run**. Change a criterion only when the product requirement changes.

| ID | What must work |
| --- | --- |
| AC01 | Save a profile, draft, review, approve, reopen from History and export a PDF |
| AC02 | Accept pasted text, public links and uploads. A reference resume stays optional and only guides style. |
| AC03 | Block unsupported numbers, point to the cited note and accept a verified correction |
| AC04 | Keep work and projects, sort roles newest first, and keep project titles and links |
| AC05 | Keep note history, confirm large removals and refuse stale saves |
| AC06 | Keep profile and settings separate, protect local requests and never reveal the saved key |
| AC07 | Export up to two Letter pages and refuse longer resumes instead of cutting content |
| AC08 | Reuse approved and safe-list wording only when current notes support it |
| AC09 | Show direct, related and missing evidence before drafting |
| AC10 | Apply requirement feedback, add Skills and Education from the profile, and explain errors clearly |
| AC11 | Edit, shorten, remove, restore and repair single bullets without touching approved copies |
| AC12 | Save a draft written by another AI client without a key, and export Word |
| AC13 | Compare sources, remember decisions and block approval when evidence has changed |

The test behind each criterion is listed in [`scripts/acceptance.py`](../scripts/acceptance.py).

## Check a real deployment

Automated tests can't prove that email, Google or a real AI client works. Use a test account and made-up data, and work through this list:

- [ ] The sign-in page loads, and `/mcp` returns 401 without a token
- [ ] `/.well-known/oauth-authorization-server` shows your own address
- [ ] A new user can sign up, sign in and approve a client
- [ ] The client lists twelve tools
- [ ] A draft can be saved, approved and downloaded in both formats
- [ ] Disconnecting the client removes its access
- [ ] A second account can't open the first account's resumes (public and paid servers)
- [ ] Password reset works, if you enabled it

Record the client, the site and the result. Leave out notes, codes, links and QR screenshots.

## GitHub Projects setup

The MVP regression workflow can show each criterion as a card on a GitHub Project. This is optional, but until it is set up the **Update the project from main** step fails with a message. The test results are still published.

1. Create a personal GitHub Project and note the number in its URL.
2. In the Project's settings, add a single-select field called **Pursuit Kit regression** with the options **Passed**, **Failed** and **Not run**.
3. In the repository, open **Settings → Secrets and variables → Actions** and add:

   | Type | Name | Value |
   | --- | --- | --- |
   | Variable | `MVP_PROJECT_NUMBER` | The Project number |
   | Variable | `MVP_PROJECT_OWNER` | Only if the Project belongs to a different account |
   | Secret | `MVP_PROJECT_TOKEN` | A classic token with the `project` and `repo` scopes |

4. Run **Actions → MVP regression → Run workflow** on `main`. The first run creates one card per criterion.

If the update step fails, match its message:

| Message | Fix |
| --- | --- |
| Token rejected | Create a new token and save it again. |
| Project write scope required | Use the `project` scope. `read:project` is not enough. |
| Project access denied or missing | Check the field from step 2, the Project number, and that the token's owner can edit the Project. |
| GraphQL operation rejected | Note the operation name and the run link, and open an issue. |

Runs on other branches never update the Project. See [GitHub's guide](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/automating-projects-using-actions) for background.
