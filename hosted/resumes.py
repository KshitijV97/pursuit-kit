"""Evidence and revision operations shared by the hosted website and connected clients."""
from uuid import uuid4

import career

from sqlalchemy import select

from app import (
    DraftEvidenceError, PROFILE_FIELDS, UserError, active_bullets, attach_project_details,
    check_current_evidence, complete_core_sections, display_job_brief, draft_eligible, editor_wording,
    evidence, model_evidence, profile_sections, section_for_source, text, validate_draft,
)
from job_match import match_job
from hosted.store import Account, Run


def workspace(session, owner, *, paid=False, locked=False):
    account = session.get(Account, owner, with_for_update=locked)
    if not account or (paid and not account.paid):
        raise UserError("Start or renew your Pursuit Kit test subscription on the website.")
    return account


def review_inputs(profile, job):
    job = text(job, 36000, "Job description")
    if len(job) < 20:
        raise UserError("Paste the job duties and qualifications first.")
    records = [item for item in evidence(career.review(profile.get("career", ""), profile.get("review", {}))[1])
               if draft_eligible(item) and section_for_source(item)]
    if not profile.get("name") or not records:
        raise UserError("Save your name and career notes on the website first.")
    brief, ranked = match_job(job, records)
    local = profile_sections(ranked)
    sections = {row["section"] for row in local}
    candidates = model_evidence([row for row in ranked if section_for_source(row) not in sections], brief)
    return brief, ranked, local, sections, candidates


def prepare(sessions, owner, job):
    with sessions() as session:
        profile = workspace(session, owner, paid=True).profile
        brief, ranked, _, sections, candidates = review_inputs(profile, job)
        return {"requirements": display_job_brief(brief, ranked), "local_sections": sorted(sections),
                "evidence": [{**row, "section": section_for_source(row)} for row in candidates]}


def save_draft(sessions, owner, job, label, bullets, compute=None):
    with sessions.begin() as session:
        profile = workspace(session, owner, paid=True, locked=True).profile
        brief, ranked, local, sections, candidates = review_inputs(profile, job)
        issues = []
        try:
            drafted = validate_draft({"bullets": bullets}, candidates, allow_empty=bool(local), local_sections=sections)
        except DraftEvidenceError as exc:
            drafted, issues = exc.valid, exc.issues
        matched = {key for requirement in brief if requirement["status"] == "direct"
                   for key in requirement["evidenceIds"]}
        rows = complete_core_sections(drafted + local, ranked, job, allow_incomplete=bool(issues), matched_ids=matched)
        for row in rows:
            separator = " · " if row["section"] == "Skills" else ", "
            row["text"] = row["text"].replace(" — ", separator)
        identifier = uuid4().hex
        run = {"id": identifier, "revision": 0, "contact": {key: profile.get(key, "") for key in PROFILE_FIELDS},
               "label": text(label, 120, "Role label") or "Resume draft", "approved": False,
               "bullets": attach_project_details(rows, ranked), "issues": issues, "compute": compute or {}}
        session.add(Run(id=identifier, owner=owner, document=run))
        return run


def update_draft(sessions, owner, run_id, revision, edits, removed, discard, approve):
    with sessions.begin() as session:
        profile = workspace(session, owner, paid=True, locked=True).profile
        row = session.scalar(select(Run).where(Run.id == run_id, Run.owner == owner).with_for_update())
        if not row:
            return None
        run = row.document
        if run["approved"] or revision != str(run["revision"]):
            raise UserError("This draft changed. Reopen it before saving or approving.")
        if approve:
            if run["issues"] or not active_bullets(run):
                raise UserError("Resolve the flagged proposals and keep at least one bullet before approving.")
            check_current_evidence(run, career.review(profile.get("career", ""), profile.get("review", {}))[1])
            row.document = {**run, "approved": True, "revision": run["revision"] + 1}
            return row.document
        revised = []
        for index, bullet in enumerate(run["bullets"]):
            item = dict(bullet)
            if index in removed:
                item["removed"] = True
            else:
                item.pop("removed", None)
                if index in edits and edits[index] != bullet["text"]:
                    item["text"] = editor_wording(edits[index], bullet["source"])
            revised.append(item)
        row.document = {**run, "bullets": revised, "issues": [] if discard else run["issues"],
                        "revision": run["revision"] + 1}
        return row.document
