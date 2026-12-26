"""Select diverse project evidence and assemble the hosted client's cited outline."""
import re
from collections import defaultdict

from app import UserError, editor_wording, resolve_source, section_for_source
from job_match import DELIVERY_VERB, IMPACT, match_words, skill_tags

GUIDE = (
    "Start with one or two Summary bullets, each citing a current note. First show relevant experience "
    "and impact, then connect a demonstrated strength or degree to the requested role. Never invent "
    "tenure, goals or credentials. Prioritize distinct production decisions, outcomes and leadership. "
    "Select up to four relevant completed projects from the evidence, usually one or two results each. "
    "Prefer measured results and individual contributions. You may omit unrelated hackathons. "
    "Use concise Skills bullets from the supplied skill notes when useful. Education is automatic. "
    "Use up to 24 body bullets plus the summary. Use both pages when supported unless a shorter resume is requested. "
    "Check layout.pdf_pages and revise overflow before approval. If room_for_more_evidence is true, "
    "look for additional distinct results before review. Never pad or duplicate claims."
)


def shortlist(job, ranked):
    """Rank entire projects so stack notes and results can support each other."""
    groups = defaultdict(list)
    for row in ranked:
        if section_for_source(row) == "Projects" and row["heading"]:
            groups[row["heading"]].append(row)
    terms, skills = match_words(job), skill_tags(job)

    def score(note):
        return (len(terms & match_words(note)) + 3 * len(skills.keys() & skill_tags(note).keys())
                + 2 * bool(IMPACT.search(note)) + bool(DELIVERY_VERB.search(note)))

    choices = []
    for heading, rows in groups.items():
        if re.search(r"\b(?:design stage|no code yet|planned only)\b", heading, re.I):
            continue
        notes = [r for r in rows if not r["evidence"].lower().startswith(("stack:", "http"))]
        if not notes:
            continue
        notes.sort(key=lambda r: -score(r["evidence"]))
        description = heading + " " + " ".join(r["evidence"] for r in rows)
        choices.append((score(description), heading, [r["id"] for r in notes[:2]]))
    return [{"heading": heading, "evidence_ids": ids}
            for _, heading, ids in sorted(choices, key=lambda item: -item[0])[:4]]


def summary_rows(proposals, candidates):
    if len(proposals) > 2:
        raise UserError("Keep the summary to one or two supported points.")
    lookup = {r["id"]: r for r in candidates}
    result = []
    for item in proposals:
        source = resolve_source(candidates, lookup, item["id"], item["source_excerpt"])
        if not source or source["id"] != item["id"] or section_for_source(source) not in (
                "Experience", "Education", "Projects", "Skills"):
            raise UserError("Cite an exact current experience, education, project or skill note for the summary.")
        wording = editor_wording(item["text"], source)
        if any(r["text"].casefold() == wording.casefold() for r in result):
            raise UserError("Use distinct summary points.")
        result.append({"section": "Summary", "text": wording, "source": source})
    return result
