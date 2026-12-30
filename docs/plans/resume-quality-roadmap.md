# Plan: better resumes

> **Status: features built, measurement still to do.** Status reviewed December 30, 2026. For current behavior, read the [architecture](../architecture.md).

## Goal

Start from resumes the user has already approved, keep strong wording that still fits, and check every reused claim against current notes.

## Progress

| Milestone | Built | Still to do |
| --- | --- | --- |
| **1. Reuse approved wording** ([issue 42](https://github.com/KshitijV97/pursuit-kit/issues/42), closed) | Reuse from History or a safe list, checked against current notes | Measure review time across ten postings |
| **2. Match before drafting** ([issue 43](https://github.com/KshitijV97/pursuit-kit/issues/43)) | Direct, related and missing evidence, plus feedback that changes the draft | Test with human readers |
| **3. Edit single bullets** ([issue 44](https://github.com/KshitijV97/pursuit-kit/issues/44)) | Edit, shorten, remove, restore and repair. Approval freezes the revision. | Measure editing time and claim accuracy |
| **4. Check exported files** ([issue 45](https://github.com/KshitijV97/pursuit-kit/issues/45)) | PDF and Word export, with automated pagination checks | Show users the text extracted from their file, with help for missing or reordered fields |

## How we will judge each milestone

**1. Reuse**

- A related job keeps fitting approved wording. An unrelated job drops it.
- Changed evidence is never reused silently.
- New users can still finish a resume from notes alone.
- Aim for at least 25% less median review time on similar jobs. This target is a guess until we have a baseline.

**2. Match**

- Tests catch misused numbers and overstated responsibility.
- A co-op posting keeps relevant work and projects.
- In a blind comparison, readers find the candidate's fit and best work faster than before.

**3. Edit**

- Editing one bullet never changes another.
- A stale edit can't overwrite an approved version.
- The export matches exactly what was approved.

**4. Export**

- One- and two-page files keep their reading order and content.
- Deliberately broken files reveal missing or reordered sections.
- Users can see the extracted text and fix page problems.
- Results describe our own check, never an employer's applicant tracking system.

Useful background: [Greenhouse on failed parsing](https://support.greenhouse.io/hc/en-us/articles/200989175-Unsuccessful-resume-parse) and [Lever on resume parsing](https://help.lever.co/s/article/Understanding-Resume-Parsing).

## How to measure

- Use ten representative postings covering software and AI platform engineering. Include similar jobs, unrelated jobs, a sparse profile, misleading keywords, and co-op and senior roles.
- Compare the same job and profile before and after a change.
- Record median review time, edits made, and how many reused bullets survive to approval.
- Allow no known invented claims in the review sample.
- Use made-up data in CI. Keep real resumes on the owner's computer.

## What good wording looks like

| Evidence | Prefer | Flag |
| --- | --- | --- |
| Helped test a deployment tool used by four teams. | Tested a deployment tool used by four internal teams. | Owned the rollout and cut incidents by four. |
| Built a CI check for model output parity. No speed result recorded. | Built a CI check that compares converted model outputs with the original model. | Accelerated model deployment and improved reliability. |

## Ideas from other projects

These come from reading the source at the linked versions.

| Project | Useful idea |
| --- | --- |
| [Claude Resume Kit](https://github.com/ARPeeketi/claude-resume-kit/blob/69930e9de21d5595f9b8c9427adc9c51a9fcbc0e/.claude/skills/make-resume/SKILL.md#L88-L169) | Sort requirements into direct, transferable and gaps, and plan bullets before writing |
| [ResumeProof](https://github.com/caihhhhhh/resume-proof/blob/7791aa1a2d8290632622e19210db2af6e06e484d/references/workflow.md#L3-L47) | Record the scope of each claim, and compare the exported file with the approved text |
| [Roger](https://github.com/marswangyang/Roger/blob/eb807a904ac8fe70c54664e5901c6ec725732fc2/.gemini/skills/experience-selector/SKILL.md#L23-L66) | Keep highly relevant older work, and offer shortening when content overflows |
| [Resume Matcher](https://github.com/srbhr/Resume-Matcher/blob/959e4587dab33d7ff849d822b8182e11e7669dfc/apps/backend/app/services/ats_parse/roundtrip.py#L235-L349) | Compare extracted PDF text with expected fields, and keep that separate from job fit |
