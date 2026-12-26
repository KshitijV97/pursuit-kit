# Pursuit Kit agent instructions

[Claude Code and OpenCode handoff, release checks and roadmap](docs/handoff.md)

## Resume layout

Use the full two pages for resumes whenever the evidence supports it, unless the user or posting specifies a different length. Prioritize concrete examples of ownership, technical decisions, leadership and measurable outcomes. Use compact spacing to make room for more relevant experience. Balance work history and selected projects across pages, keep headings with their content, and check the rendered page breaks. Prefer readable spacing and concise wording. Leave space when additional material would repeat a point or dilute the fit.

## Pull requests

Before opening a pull request or pushing a follow-up to one, inspect the complete change against the PR's actual base branch. Use `git diff --stat <base>...HEAD`, `git diff <base>...HEAD`, and the relevant commit log. Include all material changes on the branch, including deletions, review fixes, tests, documentation, and workflow changes.

- **Title:** Start with a Conventional Commit prefix. Name the main user-visible outcome and the important technical scope when it helps a reviewer identify the change. Use a title such as `fix: preserve career profile history when saving edited notes`. A branch name or a generic title such as “Update app” is insufficient.
- **Description:** Fill in the [pull request template](.github/pull_request_template.md). Explain the original problem and what a user or operator can now do. Then explain how the implementation produces that behavior, including the important paths, inputs and outputs, data or API changes, failure handling, security and privacy effects, CI, and configuration where relevant. Cover every material group in the diff. Use concrete examples or a small diagram when they clarify behavior.
- **Evidence:** Give the commands, scenarios, counts, or check-run links that show what was verified. State which checks still need to run and why. Record compatibility, setup or migration steps, rollback considerations, and linked follow-up issues when they apply. Keep keys, personal career notes, and real resumes out of the PR.
- **Keep it current:** After adding follow-up changes, compare the title and description with the complete diff again. Update the existing PR so it describes the current branch as a whole. If you cannot update GitHub, provide the completed title and body and name the blocker.
