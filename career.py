"""Reconcile source excerpts without rewriting the original career document."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re


class ReviewError(ValueError):
    pass


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def normalized(value):
    return " ".join(value.casefold().split()).rstrip(".")


def clean(value, limit=500):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ReviewError(f"Enter one line of up to {limit} characters.")
    return value.strip()


def fact_key(value):
    label, sep, _ = value.partition(":")
    if sep and normalized(label) in {"title", "dates", "start date", "end date", "job title", "employer", "role"}:
        return normalized(label)
    return re.sub(r"\d+(?:[.,]\d+)*", "<number>", normalized(value))


def review(notes, state):
    """Return the review queue and a projection for the existing evidence parser."""
    lines = notes.split("\n")
    groups, facts = {}, {}
    category = heading = scope = ""

    def add(group, key, value, source, line=None):
        identifier = digest([group, key])
        item = facts.setdefault(identifier, {"id": identifier, "group": group, "key": key,
                                             "options": [], "lines": []})
        item["options"].append({"source": source, "value": value})
        if line is not None:
            item["lines"].append(line)

    for index, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("# "):
            category, heading, scope = line[2:].strip(), "", ""
        elif line.startswith("## "):
            heading, scope = line[3:].strip(), ""
        elif category and line and not line.startswith(("[", "<!--")):
            value = line.removeprefix("- ").strip()
            if not value or re.fullmatch(r"(?:[^:]+:\s*)?\[[^]]+\]", value):
                continue
            if not scope:
                scope = digest([normalized(category), normalized(heading)])
                groups.setdefault(scope, {"id": scope, "category": category, "heading": heading})
                if heading:
                    add(scope, "@heading", heading, "Career notes")
            add(scope, fact_key(value), value, "Career notes", index)

    for item in facts.values():
        if item["key"] != "@heading":
            groups[item["group"]].setdefault("notes", []).extend(o["value"] for o in item["options"])

    for snapshot in state.get("sources", {}).values():
        group = snapshot["group"]
        groups.setdefault(group["id"], group)
        for claim in snapshot["claims"]:
            add(group["id"], claim["key"], claim["value"], snapshot["source"])

    # Only pair claims explicitly confirmed as referring to the same fact.
    for related, primary in state.get("pairs", {}).items():
        if related in facts and primary in facts:
            other = facts.pop(related)
            for field in ("lines", "options"):
                facts[primary][field].extend(other[field])
            facts[primary]["paired"] = True

    pending, resolved, editable, additions, blocked = [], [], [], {}, set()
    titles = {key: group["heading"] for key, group in groups.items()}
    for identifier, item in facts.items():
        options = item["options"]
        indexes = item.pop("lines")
        values = sorted({normalized(option["value"]) for option in options})
        answer = state.get("answers", {}).get(identifier)
        has_note = any(o["source"] == "Career notes" for o in options)
        if answer and answer["values"] == values:
            selected = answer["value"]
            item["selected"] = selected
            resolved.append(item)
        elif has_note and not answer and not item.get("paired") and (len(values) == 1 or len(indexes) == len(options)):
            selected = options[0]["value"]
            if len(values) == 1:
                editable.append({**item, "selected": selected})
            elif item["key"] != "@heading":
                # Multiple original notes can legitimately have similar numbers.
                continue
        else:
            selected = ""
            pending.append({**item, "previous": answer and answer["value"], "conflict": len(values) > 1})
        group = item["group"]
        if item["key"] == "@heading":
            if not selected:
                blocked.add(group)
            titles[group] = selected
        else:
            if indexes and (answer or len(values) > 1):
                for index in indexes:
                    lines[index] = ""
                if selected:
                    lines[indexes[0]] = "- " + selected
                    item["line"] = indexes[0] + 1
            elif not indexes and selected:
                additions.setdefault(group, []).append((item, selected))

    scope = category = ""
    for i, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("# "):
            category, scope = line[2:].strip(), ""
        elif line.startswith("## "):
            scope = digest([normalized(category), normalized(line[3:])])
            if scope in titles and titles[scope] != line[3:]:
                lines[i] = "## " + titles[scope] if titles[scope] else ""
        elif scope in blocked:
            lines[i] = ""
    for scope, items in additions.items():
        if scope not in blocked:
            lines.extend(["", "# " + groups[scope]["category"]])
            if titles[scope]:
                lines.append("## " + titles[scope])
            for item, value in items:
                lines.append("- " + value)
                item["line"] = len(lines)
    summary = {"revision": digest([notes, state]), "groups": list(groups.values()),
               "pending": pending, "resolved": resolved, "editable": editable,
               "sources": [{k: row[k] for k in ("source", "group", "updated")} for row in state.get("sources", {}).values()]}
    return summary, "\n".join(lines)


def change(notes, state, payload):
    view, _ = review(notes, state)
    if payload.get("revision") != view["revision"]:
        raise ReviewError("The profile changed. Refresh the review before saving.")
    action = payload.get("action")
    if action == "import":
        kind = payload.get("kind")
        if kind not in ("Resume", "LinkedIn", "Note"):
            raise ReviewError("Choose a source.")
        source = kind + " · " + clean(payload.get("label"), 100)
        group = next((g for g in view["groups"] if g["id"] == payload.get("group")), None)
        if not group:
            if payload.get("group"):
                raise ReviewError("Choose a current role or project.")
            title = clean(payload.get("heading"), 250)
            category = payload.get("category", "Work experience")
            if category not in ("Work experience", "Projects", "Education", "Skills", "Hackathons", "Certifications", "Courses"):
                raise ReviewError("Choose a valid career section.")
            group = {"id": digest([normalized(category), normalized(title)]), "category": category, "heading": title}
        raw = payload.get("content")
        if not isinstance(raw, str) or len(raw) > 36000:
            raise ReviewError("Paste a source excerpt of up to 36,000 characters.")
        claims = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            value = clean(re.sub(r"^(?:[-*•]|##)\s+", "", line.strip()))
            key = "@heading" if line.strip().startswith("## ") else fact_key(value)
            claims.append({"value": value, "key": key})
        if any(c["key"] == "@heading" for c in claims) and not group["heading"]:
            raise ReviewError("Choose a role with a heading before comparing titles or dates.")
        if not claims or len(claims) > 100:
            raise ReviewError("Include 1 to 100 facts, one per line.")
        if payload.get("compare"):
            target = clean(payload["compare"])
            if len(claims) != 1 or target not in group.get("notes", []):
                raise ReviewError("Compare one excerpt with an existing note.")
            claims[0]["key"] = fact_key(target)
        sources = dict(state.get("sources", {}))
        key = digest([normalized(source), group["id"]])
        snapshot = {"source": source, "group": {k: group[k] for k in ("id", "category", "heading")}, "claims": claims, "raw": raw}
        if key in sources and sources[key]["raw"] == raw and sources[key]["claims"] == claims:
            return state
        if len(sources) >= 60 and key not in sources:
            raise ReviewError("The source limit has been reached.")
        sources[key] = dict(snapshot, updated=datetime.now(timezone.utc).isoformat())
        return {**state, "sources": sources}
    if action == "compare":
        primary, related = clean(payload.get("primary"), 64), clean(payload.get("related"), 64)
        items = {item["id"]: item for key in ("editable", "pending", "resolved") for item in view[key]}
        pairs = state.get("pairs", {})
        if (primary == related or primary not in items or related not in items or primary in pairs
                or related in pairs or related in pairs.values()
                or items[primary]["group"] != items[related]["group"]
                or any(items[key]["key"] == "@heading" for key in (primary, related))):
            raise ReviewError("Choose two separate claims for the same role.")
        return {**state, "pairs": {**pairs, related: primary}}
    if action == "unpair":
        primary = clean(payload.get("id"), 64)
        return {**state, "pairs": {k: v for k, v in state.get("pairs", {}).items() if v != primary},
                "answers": {k: v for k, v in state.get("answers", {}).items() if k != primary}}
    if action == "undo":
        answers = dict(state.get("answers", {}))
        identifier = clean(payload.get("id"), 64)
        if identifier not in answers:
            raise ReviewError("Choose a saved decision.")
        del answers[identifier]
        return {**state, "answers": answers}
    if action == "resolve":
        item = next((f for f in view["pending"] + view["resolved"] + view["editable"] if f["id"] == payload.get("id")), None)
        if not item:
            raise ReviewError("Choose a current question.")
        value = "" if payload.get("skip") is True else clean(payload.get("value"))
        answer = {"values": sorted({normalized(o["value"]) for o in item["options"]}), "value": value}
        return {**state, "answers": {**state.get("answers", {}), item["id"]: answer}}
    if action == "remove":
        sources = {k: v for k, v in state.get("sources", {}).items()
                   if (v["source"], v["group"]["id"]) != (payload.get("source"), payload.get("group"))}
        remaining = {c["key"] for v in sources.values() if v["group"]["id"] == payload.get("group")
                     for c in v["claims"]}
        removed = {digest([payload.get("group"), c["key"]]) for k, v in state.get("sources", {}).items()
                   if k not in sources for c in v["claims"] if c["key"] not in remaining}
        return {**state, "sources": sources,
                "answers": {k: v for k, v in state.get("answers", {}).items() if k not in removed}}
    raise ReviewError("Choose a career action.")
