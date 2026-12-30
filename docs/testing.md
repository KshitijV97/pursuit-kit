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
| `.venv/bin/python scripts/build_guide.py --output dist/guide --google-origin https://pursuit-kit-public.onrender.com` | Deterministic static guide build (add `--email-origin` for both workspaces) |
| `.venv/bin/python scripts/check_guide.py --directory dist/guide` | Generated guide HTML links, assets and `_headers` policy |
| `.venv/bin/python scripts/smoke_container.py --image pursuit-kit:local` | Read-only container smoke after `docker build --platform linux/amd64 -t pursuit-kit:local .` |
| `python deploy/cloud-run/release.py --environment email-staging ...` | Cloud Run dry run; no cloud calls without `--apply` (see [release guide](../deploy/cloud-run/README.md)) |

The desktop window tests are skipped unless you also install `requirements-harness.txt`.

### Disposable PostgreSQL checks

`tests.hosted.test_runtime.PostgresRuntime` skips unless `POSTGRES_TEST_URL`
points at a disposable PostgreSQL database. Use synthetic credentials and a
local container, for example:

```sh
docker run --rm -d --name pursuit-pg -e POSTGRES_PASSWORD=synthetic \
  -e POSTGRES_USER=postgres -e POSTGRES_DB=pursuit_test \
  -p 127.0.0.1::5432 postgres:16-alpine
PORT=$(docker port pursuit-pg 5432/tcp | sed 's/.*://')
POSTGRES_TEST_URL="postgresql://postgres:synthetic@127.0.0.1:$PORT/pursuit_test?sslmode=disable" \
  .venv/bin/python -m unittest tests.hosted.test_runtime.PostgresRuntime -v
docker rm -f pursuit-pg
```

CI runs the same opt-in test with a temporary `postgres:16-alpine` service and
synthetic credentials. No production secrets are used.

## Pre-commit hooks

These run on every commit and stop it when something is wrong. Set them up once per clone:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/pre-commit install
```

| Hook | What it protects |
| --- | --- |
| **File checks** | Trailing spaces, file endings, YAML and JSON syntax, merge markers, clashing names, and files over 500 KB |
| **Ruff** | Likely Python bugs, such as unused imports and undefined names. It doesn't reformat code. Rules are in [`ruff.toml`](../ruff.toml). |
| **Gitleaks** and private key check | Keys and tokens in your staged changes |
| **Private files** | Blocks `.pursuit-kit/`, `.env` files, personal notes and OpenTofu state or variables, even if you force-add them |
| **Docs links** | Broken links between pages, using [`scripts/check_docs.py`](../scripts/check_docs.py). It doesn't check websites. |
| **Unit tests** | Runs when Python, shell or browser files change |

The first run downloads the tools and takes longer. To check the whole repository at any time:

```sh
.venv/bin/pre-commit run --all-files
```

Some hooks fix the file for you and still stop the commit. Review the change, stage it and commit again. CI runs the same hooks except Gitleaks, which only reads staged changes, so install the hooks to get that protection.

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
| **Lint, types, tests and build** | Runs the pre-commit hooks except Gitleaks, checks Python syntax, then runs the unit and hosted tests. Despite the name, no type checker runs yet. | Yes |
| **Regression gate** | Runs the sanity suite | Yes |
| **Infrastructure checks** | Formats, validates and tests the [OpenTofu configuration](../deploy/cloud-run/infra/main.tf) with a mocked provider. Run `tofu init -backend=false` and `tofu test` in that folder to repeat it. | No |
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
