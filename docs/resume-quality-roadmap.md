# Resume quality roadmap

Prioritize the resumes the owner has already approved. For a similar job, start from those editorial choices and preserve strong wording where it still fits. Use the career profile to verify every reused claim and fill evidence-backed gaps. Each milestone below ships a complete local workflow from job description to approved PDF.

## Progress as of 2026-12-26

The milestones below preserve the original local plan and its measurement targets. See [local generation](architecture.md) and [hosted drafting](reference.md#hosted-drafting-and-approval) for current behavior.

| Milestone | Implemented | Still to verify or build |
| --- | --- | --- |
| 1 · Reuse | Users can select approved History or safe-list wording. Reuse checks current evidence. | Measure review time and retained wording across the proposed ten postings. |
| 2 · Match | The local preview separates direct matches, related evidence and gaps. Feedback changes drafting. | Benchmark role fit and review ownership and metric meaning with human readers. |
| 3 · Edit | Users can edit, shorten, remove, restore or repair a bullet. Approval freezes the resume revision. | Evaluate editing time and claim accuracy. Approval applies to the entire revision. |
| 4 · Export | Browser PDF and editable Word output exist. Tests exercise pagination and content retention. | Add an end-user extracted-text comparison and recovery guidance for missing or reordered fields. |

## Historical baseline before these milestones

The original generator sent the job description, eligible Markdown evidence, role preference, and basic reference-resume statistics to OpenCode Go in one call. The response selected, wrote, and ordered up to 16 bullets together. Local validation checked citations, literal numbers and links. When the draft lacked core sections, a word-overlap fallback copied career notes into it. The browser enforced the two-page limit at print time. History stored approved runs. At the time, generation ignored them. [Generation and export implementation](../app.py) · [Architecture](architecture.md)

- **Weak first drafts are hard to recover from.** Selection, writing, and allocation happen together. Missing content can be replaced by a raw career note, ranked by shared words without distinguishing key requirements from boilerplate. A single invalid citation or metric can reject the draft before review.
- **A matching citation does not verify the claim.** A synthetic check against `validate_draft` accepted “Owned rollout of the deployment tool and cut production incidents by 4” with the source “Helped test a deployment tool used by 4 internal teams.” The number is present, but it refers to teams. The text also overstates ownership.
- **Approval did not improve the next draft.** Reference uploads supply section names, bullet count and average bullet length. An unchanged note acquired a different evidence ID when a blank line was added above it in a synthetic test because the ID includes the line number.
- **Export checks cover fit and content retention.** Current tests already exercise Chromium PDF output. The remaining risk is whether the final file preserves contact, dates, and reading order in extracted text across representative resumes. [Current MVP verification](testing.md)

## What the other projects implement

Reviewed source at the pinned commits below. ResumeProof's three repository tests passed. The other findings are from source inspection. The reuse proposal is based on Pursuit Kit's own approved History and the product requirement to start from it.

| Project | What the source shows | Takeaway for Pursuit Kit |
| --- | --- | --- |
| Claude Resume Kit | Its Claude skill classifies requirements as direct, transferable or gaps, then records evidence IDs and a bullet plan before writing. The critique reviews recruiter scanning, attribution and metrics from multiple perspectives. These are agent instructions and an author-defined rubric. [Requirement analysis](https://github.com/ARPeeketi/claude-resume-kit/blob/69930e9de21d5595f9b8c9427adc9c51a9fcbc0e/.claude/skills/make-resume/SKILL.md#L88-L115) · [Bullet plan](https://github.com/ARPeeketi/claude-resume-kit/blob/69930e9de21d5595f9b8c9427adc9c51a9fcbc0e/.claude/skills/make-resume/SKILL.md#L119-L169) · [Critique rubric](https://github.com/ARPeeketi/claude-resume-kit/blob/69930e9de21d5595f9b8c9427adc9c51a9fcbc0e/resume_builder/reference/critique_framework.md#L73-L147) | Adopt explicit evidence coverage and a short review. Use role-specific engineering examples in place of academic publication rules. |
| ResumeProof | The workflow records confirmed claims, scope and caveats. The CLI hashes approved draft text and checks PDF text for required and forbidden phrases. Its delivery test uses different approved and delivered text, so the approval alone leaves artifact equivalence unverified. [Claim workflow](https://github.com/caihhhhhh/resume-proof/blob/7791aa1a2d8290632622e19210db2af6e06e484d/references/workflow.md#L3-L47) · [QA and delivery](https://github.com/caihhhhhh/resume-proof/blob/7791aa1a2d8290632622e19210db2af6e06e484d/scripts/resume_proof.py#L196-L269) · [Delivery test](https://github.com/caihhhhhh/resume-proof/blob/7791aa1a2d8290632622e19210db2af6e06e484d/tests/test_workflow.py#L37-L78) | Preserve the meaning and scope of each claim across successive resumes. Compare the exported artifact with the approved revision. |
| Roger | The Gemini selection skill prioritizes role-relevant career evidence. The LaTeX skill asks the agent to condense and recompile when content overflows. The server compiles the document and checks for a PDF. The reviewed paths contain no independent check of ATS field extraction. [Selection skill](https://github.com/marswangyang/Roger/blob/eb807a904ac8fe70c54664e5901c6ec725732fc2/.gemini/skills/experience-selector/SKILL.md#L23-L66) · [Layout workflow](https://github.com/marswangyang/Roger/blob/eb807a904ac8fe70c54664e5901c6ec725732fc2/.gemini/skills/resume-latex-pdf-generator/SKILL.md#L105-L127) · [Compiler](https://github.com/marswangyang/Roger/blob/eb807a904ac8fe70c54664e5901c6ec725732fc2/mcp-latex-server/latex_server.py#L743-L799) | Keep highly relevant older work and offer an explicit shortening step when strong content exceeds the page limit. |
| Resume Matcher | It distinguishes terms missing from a tailored resume from terms absent in the master resume. Its export check compares PDF text against expected fields and flags missing, garbled or reordered content. Its job score combines repository-defined heuristics. [Keyword gaps](https://github.com/srbhr/Resume-Matcher/blob/959e4587dab33d7ff849d822b8182e11e7669dfc/apps/backend/app/services/refiner.py#L217-L266) · [PDF round-trip checks](https://github.com/srbhr/Resume-Matcher/blob/959e4587dab33d7ff849d822b8182e11e7669dfc/apps/backend/app/services/ats_parse/roundtrip.py#L235-L349) · [Combined verification](https://github.com/srbhr/Resume-Matcher/blob/959e4587dab33d7ff849d822b8182e11e7669dfc/apps/backend/app/mcp_server/tools/verify_resume.py#L68-L121) | Show job coverage separately from document extraction. Report affected fields and retain a plain-text preview. |

## Original milestones and acceptance criteria

### MVP 1 — Start from an approved resume or safe list

[Implementation milestone](https://github.com/KshitijV97/pursuit-kit/issues/42)

When the owner enters a new job description, offer a recommended approved resume from History and allow them to choose a different one or start fresh. Compare the job with approved resume content and role focus using simple local matching. Keep a small set of relevant, eligible bullets verbatim and let OpenCode Go write only the missing pieces from current evidence. Show which bullets were reused and from which resume. Reuse works even if the owner has only one approved resume.

- Derive the initial candidate pool from approved run JSON. Keep drafts and style-only references out of that pool. Give the owner an explicit safe list for one or more of their own pasted or uploaded resumes. Reuse an imported line when it matches a unique current note or an approved bullet still grounded in current evidence. Keep previous approved files immutable. Transfer selected bullet text and source mapping into the new draft without carrying over its old job label, contact details, or approval.
- Revalidate each reused claim. Prefer an exact unique match of normalized evidence text, section and role against the current profile so a line move is safe. If the evidence is missing, changed, or ambiguous, omit the candidate and flag it for review. Preserve the current draft-review and approval step.
- Use a provisional benchmark of ten representative postings with profiles that cover Software Engineering and AI Platform Engineering. Compare the same job and profile with and without reuse. Track median review time, owner edits, and the share of reused bullets retained at approval. Aim for at least a 25% drop in median review time on similar jobs before making reuse the default path.
- **Ships when** a second related job keeps fitting approved wording, a different job drops irrelevant bullets, changed evidence blocks silent reuse, and a new user can still generate and approve a PDF from career notes alone.

### MVP 2 — Match the job before drafting

Show which high-priority requirements the owner can demonstrate before spending the resume budget on prose. Plan each bullet around a specific requirement and source. Fill coverage gaps using evidence with the strongest match, ownership, impact and recency. Keep previous wording where appropriate.

- Add a small job brief with duties, must-haves and preferred qualifications, each tied to a quoted posting span. Map each to direct evidence, adjacent evidence, or no evidence. Use saved terms and a small, reviewable alias list for exact technical names. Use one existing model call for the plan and any new wording initially, and validate the plan against the local candidate pool. Keep unsupported requirements visible in review and out of the resume.
- Give roles and projects an explicit section budget. Require coverage when the relevant notes exist, keep roles newest first, and make projects readable by retaining clear titles and canonical GitHub and demo links. For senior roles, prioritize ownership and results. For AI Platform roles, prioritize documented serving, evaluation, observability, reliability or cost work. For co-ops, include education alongside existing work and projects.
- Tie each metric to what it measures and which role or project earned it. Treat scope and ownership as facts, with allowed verbs grounded in the recorded contribution. Validate source memberships and literal facts in code, and surface uncertainty about qualitative claims for the owner. Keep valid bullets reviewable when another bullet fails, and block approval of unresolved claims.
- **Ships when** the synthetic tests catch misused metrics and responsibilities, a co-op posting retains available professional work and applicable projects, and a blinded comparison shows that a reader can identify the candidate's role fit and strongest accomplishments faster than with MVP 1 alone.

### MVP 3 — Edit and approve individual bullets

Show the job requirement, current sentence, and source next to one another. Let the owner edit, shorten, keep, restore or drop one bullet while the rest of the draft stays intact. Let owner-approved wording flow naturally into the next resume through MVP 1.

- Add a small draft revision model. Persist manual edits and source links, invalidate approval when text changes, and bind each approval to the exact content exported. Keep the last approved version available in History. Show how to resolve an unsupported claim by editing the sentence, selecting the correct evidence, or updating a truthful note.
- Start with plain-language rules and examples. Prefer a concrete action, the system or problem, and an evidenced result when one exists. Flag vague ownership, redundant bullets and stacked jargon as review notes. Keep model-assisted rewrites optional and scoped to the selected bullet. Compare the wording with the same evidence after each change.
- **Ships when** editing one bullet never changes another, stale edits cannot overwrite an approved version, and an approved revision exports exactly what the owner saw. Measure unsupported claims, length-related edits, and time to approval.

### MVP 4 — Check the exported resume for ATS readability

Keep a single-column, selectable-text PDF with conventional section headings, body-text contact information, consistent dates and labelled links. Provide a plain-text preview of the document and local PDF verification. The employer's requested upload format still determines what the owner should submit. [Greenhouse parse guidance](https://support.greenhouse.io/hc/en-us/articles/200989175-Unsuccessful-resume-parse) · [Lever file format and parsing guidance](https://help.lever.co/s/article/Understanding-Resume-Parsing)

- Compare text extracted from the actual PDF with the approved version. Check for missing or reordered role blocks, contact fields, dates, bullets and technical terms. Check link annotations separately. Keep one-to-two-page exports and allow the owner to shorten or remove a bullet when content overflows. Start with the existing Chromium test path and a local Poppler check for user-saved PDFs. Word export from the approved content is now available.
- Separate **document extraction**, **evidence-backed job coverage**, and **human readability** in the review. Show specific failures or gaps. Keep extraction results scoped to the local check and avoid presenting them as a vendor's ATS decision.
- **Ships when** one- and two-page PDF fixtures preserve reading order and content, broken fixtures expose missing fields and reordered sections, and the owner can inspect extracted text and recover from pagination problems.

## Scope and measurement

Keep the local Python app, Markdown career profile, existing OpenCode Go integration, and current PDF renderer. Leave hosting, MCP, databases, embedding services, additional templates and autonomous applying out of these four releases. Keep private comparison resumes, notes, and job-specific artifacts on the owner's computer. Use synthetic fixture data in CI.

Use the same postings and career profile for before-and-after comparisons. Include similar and unrelated jobs, a sparse profile, a posting with misleading repeated keywords, and co-op and senior roles. Before moving to the next release, require no known fabricated claims in the review sample, preserve all critical sections with relevant evidence, and record the median editing time. Use blind comparisons for human readability and actual extracted text for format verification. Treat the numeric target as an initial hypothesis and record the baseline before judging it.

Examples for a synthetic profile:

| Evidence | Prefer | Flag |
| --- | --- | --- |
| Helped test a deployment tool used by four teams. | Tested a deployment tool used by four internal teams. | Owned the rollout and cut incidents by four. |
| Built a CI check for model output parity. No speed result recorded. | Built a CI check that compares converted model outputs with the original model. | Accelerated model deployment and improved reliability. |
