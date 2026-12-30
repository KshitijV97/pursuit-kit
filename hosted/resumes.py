"""Evidence and revision operations shared by the hosted website and connected clients."""
from time import time
from uuid import uuid4

import career

from sqlalchemy import select

from app import (
    DraftEvidenceError, MAX_BULLETS, PROFILE_FIELDS, SOURCE_LINK, UserError, active_bullets, attach_project_details,
    check_current_evidence, complete_core_sections, confirmed_note, display_job_brief, draft_eligible, editor_wording,
    evidence, model_evidence, ordered_resume_bullets, profile_sections, reuse_identity, safe_link, section_for_source, text, validate_draft,
)
from job_match import EVIDENCE_LIMIT, match_job
from hosted.drafting import GUIDE, shortlist, summary_rows
from hosted.layout import measure
from hosted.store import Account, Run


def workspace(session, owner, *, paid=False, locked=False):
    account = session.get(Account, owner, with_for_update=locked)
    if not account or (paid and not account.paid):
        raise UserError("Start or renew your Pursuit Kit test subscription on the website.")
    return account


def review_inputs(profile, job):
    job = SOURCE_LINK.sub(" ", text(job, 36000, "Job description")).strip()
    if len(job) < 20:
        raise UserError("Include the posting text. Read the job link in your AI client or paste the duties and qualifications.")
    review, combined = career.review(profile.get("career", ""), profile.get("review", {}))
    notes = evidence(combined)
    records = [item for item in notes if draft_eligible(item) and section_for_source(item)]
    if not records and review["pending"]:
        raise UserError("Your imported facts need review. Open Career profile or use review_career "
                        "with career access enabled. Confirm relevant facts before drafting.")
    if not profile.get("name") or not records:
        raise UserError("Save your name and career notes on the website first.")
    brief, ranked = match_job(job, records)
    local = profile_sections(ranked)
    sections = {row["section"] for row in local}
    projects = shortlist(job, ranked)
    priority = {key for project in projects for key in project["evidence_ids"]}
    priority.update(row["source"]["id"] for row in local)
    # Keep the experience pool broad, even for postings with many matching projects.
    for section, count in (("Skills", 6), ("Experience", 14)):
        priority.update([r["id"] for r in ranked if section_for_source(r) == section][:count])
    pool = [r for r in ranked if r["id"] in priority]
    pool.extend(r for r in model_evidence(ranked, brief) if r["id"] not in priority)
    return brief, ranked, local, sections, pool[:EVIDENCE_LIMIT], projects, [r for r in notes if confirmed_note(r)]


def approved_source(db, owner, ref):
    row = db.scalar(select(Run).where(Run.owner == owner, Run.id == ref["run_id"]))
    if not row or not row.document["approved"] or row.document["revision"] != ref["revision"]:
        raise UserError("Choose an approved resume and its current revision.")
    return row.document


def set_baseline(sessions, owner, run_id, revision, clear):
    ref = {"run_id": run_id, "revision": revision}
    with sessions.begin() as db:
        account = workspace(db, owner, paid=True, locked=True)
        profile = dict(account.profile)
        if clear:
            if profile.get("resumeBaseline") != ref:
                raise UserError("Choose the current baseline to clear it.")
            profile.pop("resumeBaseline")
        else:
            source = approved_source(db, owner, ref)
            notes = career.review(profile.get("career", ""), profile.get("review", {}))[1]
            check_current_evidence({"bullets": [b for b in active_bullets(source) if b["section"] == "Skills"]}, notes)
            profile["resumeBaseline"] = ref
        account.profile = profile
        return {"baseline": profile.get("resumeBaseline")}


def defaults(db, owner, profile, ranked):
    ref = profile.get("resumeBaseline")
    if not ref:
        return None, []
    source = approved_source(db, owner, ref)
    current = {reuse_identity(r): r for r in ranked if section_for_source(r) == "Skills"}
    skills = []
    for bullet in active_bullets(source):
        if bullet["section"] == "Skills":
            note = current.get(reuse_identity(bullet["source"]))
            if not note:
                raise UserError("A baseline skill has changed. Update its evidence or replace or clear the baseline.")
            skills.append({**bullet, "source": note})
    return source, skills


def prepare(sessions, owner, job):
    with sessions() as session:
        profile = workspace(session, owner, paid=True).profile
        brief, ranked, _, sections, candidates, projects, _ = review_inputs(profile, job)
        source, skills = defaults(session, owner, profile, ranked)
        guide = GUIDE.format(skills="Omit Skills. Your approved skills are included automatically." if skills
                             else "Use concise Skills bullets from the supplied skill notes when useful.")
        return {"drafting_guide": guide, "project_shortlist": projects,
                "baseline_skill_count": len(skills), "uses_baseline": bool(source),
                "requirements": display_job_brief(brief, ranked), "local_sections": sorted(sections if skills else sections - {"Skills"}),
                "evidence": [{**row, "section": section_for_source(row)} for row in candidates]}


def save_draft(sessions, owner, job, label, bullets, compute=None):
    with sessions.begin() as session:
        profile = workspace(session, owner, paid=True, locked=True).profile
        brief, ranked, local, sections, candidates, _, notes = review_inputs(profile, job)
        source, skills = defaults(session, owner, profile, ranked)
        if skills:
            local = skills + [b for b in local if b["section"] != "Skills"]
            sections.add("Skills")
        summary = summary_rows([b for b in bullets if b["section"] == "Summary"], candidates)
        bullets = [b for b in bullets if b["section"] != "Summary"]
        if len(bullets) > MAX_BULLETS:
            raise UserError(f"Submit at most {MAX_BULLETS} body bullets.")
        if summary and not skills:
            sections.discard("Skills")
        issues = []
        try:
            drafted = validate_draft({"bullets": bullets}, candidates, allow_empty=bool(local), local_sections=sections)
        except DraftEvidenceError as exc:
            drafted, issues = exc.valid, exc.issues
        matched = {key for requirement in brief if requirement["status"] == "direct"
                   for key in requirement["evidenceIds"]}
        if summary or source:
            # A client outline is deliberate. Do not inject unrelated hackathons or raw project notes.
            chosen = {b["section"] for b in drafted}
            rows = drafted + [b for b in local if b["section"] not in chosen]
            if not rows and not issues:
                raise UserError("Include resume content beyond the summary.")
            rows = summary + ordered_resume_bullets(rows)
        else:
            rows = complete_core_sections(drafted + local, ranked, job, allow_incomplete=bool(issues), matched_ids=matched)
        for row in rows:
            separator = " · " if row["section"] == "Skills" else ", "
            row["text"] = row["text"].replace(" — ", separator)
        identifier = uuid4().hex
        run = {"id": identifier, "created_at": int(time()), "revision": 0,
               "contact": {key: profile.get(key, "") for key in PROFILE_FIELDS},
               "label": text(label, 120, "Role label") or "Resume draft", "approved": False,
               "bullets": attach_project_details(rows, notes), "issues": issues, "compute": compute or {}}
        if source:
            run["contact"] = dict(source["contact"])
            run["baseline"] = profile["resumeBaseline"]
            run["preferred_break"] = source.get("layout", {}).get("break_before")
        if summary or source:
            run["layout"] = measure(run)
        session.add(Run(id=identifier, owner=owner, document=run))
        return run


def edit_sources(profile, run):
    if not profile.get("allowCareerTools"):
        raise UserError("Enable career editing for connected apps to select new evidence.")
    projects = {(b["source"]["category"], b["source"]["heading"]) for b in run["bullets"]
                if b["section"] == "Projects" and b["source"]["heading"]}
    notes = career.review(profile.get("career", ""), profile.get("review", {}))[1]
    return {r["id"]: r for r in evidence(notes) if draft_eligible(r) and
            (section_for_source(r) == "Skills" or
             (section_for_source(r) == "Projects" and (r["category"], r["heading"]) in projects))}


def cited_bullet(change, sources, existing):
    source = sources.get(change["evidence_id"])
    if not source:
        raise UserError("Select current skill or project evidence from get_resume.")
    section = section_for_source(source)
    item = {"section": section, "source": source, "text": editor_wording(change["text"], source)}
    if section == "Projects":
        project = next(b for b in existing if b["section"] == section and
                       all(b["source"][k] == source[k] for k in ("category", "heading")))
        for field in ("display_title", "project_links"):
            if field in project:
                item[field] = project[field]
    else:
        item["from_profile"] = True
    return item


def contact_snapshot(saved, changes):
    result = dict(saved)
    for key, raw in changes.items():
        if key not in PROFILE_FIELDS or any(ord(c) < 32 for c in raw):
            raise UserError("Use a single line for each resume contact field.")
        value = text(raw, 250, key.capitalize())
        if key == "name" and not value:
            raise UserError("Keep a name on the resume.")
        result[key] = safe_link(value) if key in ("github", "linkedin", "portfolio") else value
    return result


def update_draft(sessions, owner, run_id, revision, edits, discard, approve, *, contact=None, additions=()):
    with sessions.begin() as session:
        profile = workspace(session, owner, paid=True, locked=True).profile
        row = session.scalar(select(Run).where(Run.id == run_id, Run.owner == owner).with_for_update())
        if not row:
            return None
        run = row.document
        if run["approved"] or revision != str(run["revision"]):
            raise UserError("This draft changed. Reopen it before saving or approving.")
        if approve:
            if run["issues"] or not any(b["section"] != "Summary" for b in active_bullets(run)):
                raise UserError("Resolve the flagged proposals and keep at least one bullet before approving.")
            check_current_evidence(run, career.review(profile.get("career", ""), profile.get("review", {}))[1])
            row.document = {**run, "approved": True, "revision": run["revision"] + 1}
            return row.document
        if not (edits or additions or contact or (discard and run["issues"])):
            raise UserError("Supply contact or bullet changes, or explicitly discard flagged proposals.")
        header = contact_snapshot(run["contact"], contact or {})
        citing = additions or any("evidence_id" in edit for edit in edits)
        sources = edit_sources(profile, run) if citing else {}
        revised = [dict(b) for b in run["bullets"]]
        seen = set()
        for edit in edits:
            index = edit["index"]
            if index in seen or not 0 <= index < len(revised):
                raise UserError("Choose each bullet index once from the reviewed version.")
            seen.add(index)
            if "text" not in edit and "removed" not in edit:
                raise UserError("Supply replacement text or a removal choice.")
            item = revised[index]
            if edit.get("removed") is True:
                item["removed"] = True
            elif edit.get("removed") is False:
                item.pop("removed", None)
            if "evidence_id" in edit:
                if "text" not in edit:
                    raise UserError("Provide the wording for the new citation.")
                replacement = cited_bullet(edit, sources, run["bullets"])
                if replacement["section"] != item["section"] or (item["section"] == "Projects" and
                        any(item["source"][k] != replacement["source"][k] for k in ("category", "heading"))):
                    raise UserError("Keep each citation in its original section and project.")
                item.update(replacement)
            elif "text" in edit and edit["text"] != item["text"]:
                item["text"] = editor_wording(edit["text"], item["source"])
        revised.extend(cited_bullet(change, sources, run["bullets"]) for change in additions)
        if citing or any(e.get("removed") is False for e in edits):
            identities = [reuse_identity(b["source"]) for b in revised
                          if not b.get("removed") and b["section"] in ("Skills", "Projects")]
            if len(set(identities)) != len(identities):
                raise UserError("Use each skill or project source only once.")
        updated = {**run, "contact": header, "bullets": revised, "issues": [] if discard else run["issues"],
                   "revision": run["revision"] + 1}
        if "layout" in run:
            updated["layout"] = measure(updated)
        row.document = updated
        return updated


def resume_view(run):
    """Indices address stored bullets even when print order differs or a bullet is hidden."""
    bullets = [{**b, "index": i} for i, b in enumerate(run["bullets"])]
    return {"run_id": run["id"], "label": run["label"], "revision": run["revision"],
            "layout": run.get("layout"), "approved": run["approved"], "contact": run["contact"], "issues": run["issues"],
            "bullets": [{"index": b["index"], "section": b["section"], "heading": b["source"]["heading"],
                         "title": b.get("display_title"), "links": b.get("project_links", []),
                         "text": b["text"], "removed": b.get("removed", False),
                         "evidence_id": b["source"]["id"], "evidence": b["source"]["evidence"]}
                        for b in ordered_resume_bullets(bullets)]}


def review_saved(sessions, owner, run_id, offset, include_sources=False):
    with sessions() as db:
        account = workspace(db, owner, paid=True)
        query = select(Run).where(Run.owner == owner)
        if run_id:
            row = db.scalar(query.where(Run.id == run_id))
            if not row:
                raise UserError("Resume not found.")
            result = resume_view(row.document)
            result["is_baseline"] = account.profile.get("resumeBaseline") == {"run_id": run_id, "revision": result["revision"]}
            result["derived_from"] = row.document.get("baseline")
            if include_sources:
                result["sources"] = [{"evidence_id": r["id"], "section": section_for_source(r),
                                      "heading": r["heading"], "evidence": r["evidence"]}
                                     for r in edit_sources(account.profile, row.document).values()]
            return result
        doc = Run.document
        rows = db.execute(query.with_only_columns(
            Run.id, doc["label"].as_string(), doc["revision"].as_integer(), doc["approved"].as_boolean(),
            doc["created_at"].as_integer()).order_by(doc["created_at"].as_integer().desc().nulls_last(),
                                                    Run.id).offset(offset).limit(21)).all()
        return {"baseline": account.profile.get("resumeBaseline"), "resumes": [{"run_id": i, "label": label, "revision": rev, "approved": approved,
                             "created_at": created} for i, label, rev, approved, created in rows[:20]],
                "next_offset": offset + 20 if len(rows) > 20 else None}
