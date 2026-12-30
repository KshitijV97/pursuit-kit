"""Build a local job brief and shortlist grounded career notes for drafting."""
import re


# Keep exact technical names and common variants reviewable. The category is used
# to find transferable experience, never to claim a different technology.
SKILLS = (
    ("Python", "languages", r"python"),
    ("Java", "languages", r"java"),
    ("Go", "languages", r"golang|(?-i:Go)"),
    ("JavaScript", "web", r"javascript|js"),
    ("TypeScript", "web", r"typescript"),
    ("React", "web", r"react(?:\.js)?"),
    ("C++", "languages", r"c\+\+"),
    ("C#", "languages", r"c#"),
    ("Rust", "languages", r"rust"),
    ("Kotlin", "languages", r"kotlin"),
    ("SQL", "data", r"sql|postgresql|postgres|mysql"),
    ("PostgreSQL", "data", r"postgresql|postgres"),
    ("MySQL", "data", r"mysql"),
    ("Snowflake", "data", r"snowflake"),
    ("Google Cloud", "cloud", r"google cloud(?: platform)?|gcp|gke"),
    ("GKE", "cloud", r"gke|google kubernetes engine"),
    ("AWS", "cloud", r"aws|amazon web services|amazon eks"),
    ("Azure", "cloud", r"(?:microsoft )?azure|aks"),
    ("Kubernetes", "cloud", r"kubernetes|k8s|gke|eks|aks"),
    ("Terraform", "cloud", r"terraform|opentofu"),
    ("Microservices", "backend", r"micro[ -]?services?"),
    ("APIs", "backend", r"apis?|restful|grpc"),
    ("Event-driven systems", "backend", r"event[ -]driven|pub/sub|kafka"),
    ("Kafka", "backend", r"kafka"),
    ("Pub/Sub", "backend", r"pub/sub"),
    ("Automated testing", "delivery", r"automated test\w*|test automation|unit test\w*|integration test\w*|test coverage|pytest"),
    ("CI/CD", "delivery", r"ci/cd|continuous integration|continuous delivery|continuous deployment|jenkins"),
    ("Code review", "delivery", r"code reviews?|reviewed (?:code|pull requests)"),
    ("Observability", "operations", r"observability|monitoring|telemetry"),
    ("Reliability", "operations", r"reliability|site reliability|readiness checks|slos?"),
    ("Model serving", "ai", r"model serving|model inference|tensorrt|onnx runtime|vllm"),
    ("Model evaluation", "ai", r"model eval\w*|output parity|model benchmarks?"),
    ("LLM workflows", "ai", r"llms?|large language models?|agentic workflows?|ai[- ]assisted (?:development|engineering)|ai tool(?:s|ing)"),
    ("PyTorch", "ai", r"pytorch"),
)
SKILL_PATTERNS = tuple(
    (name, family, re.compile(r"(?<![\w+#])(?:" + pattern + r")(?![\w+#])", re.I))
    for name, family, pattern in SKILLS
)
REQUIREMENT_LIMIT = 12
EVIDENCE_LIMIT = 48
PRIORITIES = ("Must-have", "Duty", "Preferred")
HEADINGS = re.compile(
    r"^(?:minimum |basic |required |preferred |desired |key |primary |essential )?"
    r"(?:requirements?|qualifications?|responsibilities|duties|skills|nice[- ]to[- ]haves?)"
    r"(?:\s+and\s+(?:skills|qualifications|experience))?$", re.I,
)
OTHER_HEADINGS = re.compile(r"^(?:about|who (?:we|you) are|(?:pay and )?benefits|compensation|how to apply|"
                            r"equal (?:employment )?opportunity|salary|perks|why join us|in-office expectations)\b", re.I)
ELIGIBILITY = re.compile(r"\b(?:citizenship|work authori[sz]ation|security clearance|"
                         r"currently (?:enrolled|pursuing)|pursuit of.{0,65}\bdegree|graduation date)\b", re.I)
EXPERIENCE_DURATION = re.compile(r"\byears? of (?:professional |work )?experience\b", re.I)
DELIVERY_VERB = re.compile(r"\b(?:built|designed|shipped|launched|implemented|led|developed|tested|"
                           r"deployed|automated|prototyped|owned|maintained|contributed|integrated|reviewed)\b", re.I)
HANDS_ON = re.compile(r"\b(?:build|design|develop|ship|deploy|maintain|operate|own|implement|lead|deliver)\b", re.I)
PRODUCTION_DUTY = re.compile(r"\b(?:ship (?:products|software|features)|software.{0,40}\bproduction|"
                            r"(?:deploy|release)\w*.{0,35}\bproduction)\b", re.I)
PRODUCTION_NOTE = re.compile(r"\b(?:shipped|launched|went live|to production|in production|production deployments?)\b", re.I)
TRANSFER_CUES = (
    (re.compile(r"\b(?:collaborat\w*|technical design|multi-person|working with a mentor|stakeholders)\b", re.I),
     re.compile(r"\b(?:cross[- ]team|cross[- ]functional|product owners?|code reviews?|architectur(?:e|al) reviews?)\b", re.I)),
    (re.compile(r"\b(?:frontend|backend|infrastructure|new code ?bases?|multiple languages)\b", re.I),
     re.compile(r"\b(?:front[- ]end|back[- ]end|microservices?|developer platform|cloud infrastructure)\b", re.I)),
)
IMPACT = re.compile(r"\b(?:reduced|increased|improved|saved|replaced|recovered|cut|adopted)\b|\d\s*[%×]", re.I)
POSTING_ALTERNATIVES = re.compile(r"\b(?:or|either|one of|any of|such as|e\.g\.)\b", re.I)
STOP_WORDS = frozenset("""
    about and are as been build building candidate company demonstrate demonstrated develop experience
    for from has have having helpful hiring including join knowledge learning looking minimum must
    one our people preferred required requirements role skills strong team that the their this use
    using with work worked would years you your plus technology technologies various ability
""".split())


def skill_tags(text):
    return {name: family for name, family, pattern in SKILL_PATTERNS if pattern.search(text)}


def match_words(text):
    return set(re.findall(r"[a-z][a-z0-9]{3,}", text.casefold())) - STOP_WORDS


def requirement_spans(job):
    """Keep exact posting excerpts and avoid treating boilerplate as evidence."""
    candidates = {priority: [] for priority in PRIORITIES}
    seen = set()
    lines = [re.sub(r"^\s*(?:[#•*▪–-]+\s*|\d+[.)]\s+)", "", raw).strip()
             for raw in job.splitlines()]
    structured = any(HEADINGS.fullmatch(line.partition(":")[0].strip()) for line in lines)
    heading_priority = None
    section_closed = False
    for line in lines:
        heading, separator, rest = line.partition(":")
        named_section = bool(HEADINGS.fullmatch(heading.strip()))
        if OTHER_HEADINGS.match(heading) and (separator or len(line.split()) <= 8):
            section_closed = True
        if named_section:
            section_closed = False
            name = heading.casefold()
            heading_priority = ("Preferred" if re.search(r"preferred|desired|nice", name) else
                                "Duty" if re.search(r"responsibilit|duties", name) else "Must-have")
            line = rest.strip()
        if section_closed or not line or (structured and not heading_priority):
            continue
        for span in ([line] if structured else re.split(r"(?<=[.!?])\s+(?=[A-Z])", line)):
            quote = span.strip()
            if len(quote) < 16 or len(quote) > 600 or quote.casefold() in seen:
                continue
            priority = heading_priority
            if re.search(r"\b(?:preferred|nice to have|bonus|a plus)\b", quote, re.I):
                priority = "Preferred"
            elif re.search(r"\b(?:must|required|minimum|at least)\b", quote, re.I) or ELIGIBILITY.search(quote) or EXPERIENCE_DURATION.search(quote):
                priority = "Must-have"
            elif not priority and skill_tags(quote):
                priority = "Duty" if re.match(r"^(?:build|create|design|develop|lead|maintain|ship|test)\b", quote, re.I) else "Must-have"
            if priority:
                candidates[priority].append(quote)
                seen.add(quote.casefold())
    picked = []
    for priority, cap in zip(PRIORITIES, (5, 4, 3), strict=True):
        choices = candidates[priority]
        if priority != "Must-have" and len(choices) > cap:
            earliest = sorted(range(len(choices)), key=lambda i: -bool(skill_tags(choices[i])))[:cap]
            choices = [choices[i] for i in sorted(earliest)]
        picked.extend((priority, quote) for quote in choices[:cap])
    if not picked and len(job.strip()) >= 16:
        # A short or unstructured posting still supplies relevance.
        picked = [("Duty", job.strip()[:400])]
    return picked[:REQUIREMENT_LIMIT]


def match_job(job, records):
    """Return a displayable requirement map and the evidence IDs ranked for drafting."""
    descriptions = {record["id"]: record["evidence"] for record in records}
    skills = {key: skill_tags(value) for key, value in descriptions.items()}
    words = {key: match_words(value) for key, value in descriptions.items()}
    note_order = {record["id"]: index for index, record in enumerate(records)}
    rank = {key: 0 for key in descriptions}
    recency = {}
    for row in records:
        heading = row["heading"]
        years = re.findall(r"\b(?:19|20)\d{2}\b", heading)
        recency[row["id"]] = 9999 if re.search(r"\b(?:present|current)\b", heading, re.I) else int(years[-1]) if years else 0
    brief = []
    for index, (priority, quote) in enumerate(requirement_spans(job), 1):
        tags = skill_tags(quote)
        requirement_words = match_words(quote)
        direct, related = [], []
        eligibility_only = bool(ELIGIBILITY.search(quote) or (not tags and EXPERIENCE_DURATION.search(quote)))
        if not eligibility_only:
            for key, note in descriptions.items():
                exact = tags.keys() & skills[key].keys()
                shared = len(requirement_words & words[key])
                transferable = set(tags.values()) & set(skills[key].values())
                related_work = any(requirement.search(quote) and demonstrated.search(note)
                                   for requirement, demonstrated in TRANSFER_CUES)
                score = (4 * len(exact) + min(shared, 4) + bool(DELIVERY_VERB.search(note))
                         + bool(IMPACT.search(note)))
                performed = bool(DELIVERY_VERB.search(note))
                direct_delivery = not tags and PRODUCTION_DUTY.search(quote) and performed and PRODUCTION_NOTE.search(note)
                if (exact and (not HANDS_ON.search(quote) or performed)) or (not tags and shared >= 3 and performed) or direct_delivery:
                    direct.append((score, key, exact))
                elif transferable or shared >= 2 or related_work:
                    related.append((score or 1, key, set()))
        direct_tags = set().union(*(item[2] for item in direct))
        covered = bool(direct) and (not tags or direct_tags >= tags.keys() or bool(direct_tags and POSTING_ALTERNATIVES.search(quote)))
        hits = direct if covered else direct + related
        hits.sort(key=lambda item: (-item[0], -recency[item[1]], note_order[item[1]]))
        selected_ids = [key for _, key, _ in hits[:3]]
        importance = {"Must-have": 6, "Duty": 4, "Preferred": 2}[priority]
        for score, key, _ in hits[:6]:
            rank[key] += importance * score * (2 if covered else 1)
        entry = {
            "id": f"R{index}", "priority": priority, "quote": quote,
            "status": "direct" if covered else "adjacent" if hits else "gap",
            "evidenceIds": selected_ids,
        }
        if eligibility_only:
            entry["review"] = "Confirm eligibility yourself. The app does not infer it from career notes."
        elif tags and not covered:
            missing = {name: family for name, family in tags.items() if name not in direct_tags}
            transferable_cloud = [
                name for name in ("Google Cloud", "AWS", "Azure")
                if name not in tags and any(name in skills[key] for key in selected_ids)
            ]
            if set(missing) <= {"Google Cloud", "AWS", "Azure"} and transferable_cloud:
                entry["review"] = (
                    "Transferable cloud experience: " + ", ".join(transferable_cloud)
                    + ". Highlight the cloud work you did and the skills that carry over."
                )
            elif hits:
                entry["review"] = "Use the related work shown below. Leave these unverified terms out: " + ", ".join(missing) + "."
            else:
                entry["review"] = "The notes do not demonstrate: " + ", ".join(missing) + "."
        elif EXPERIENCE_DURATION.search(quote):
            entry["review"] = "The notes show relevant work. Review the dates before making a claim about duration."
        brief.append(entry)
    job_words = match_words(job)
    for key, note in descriptions.items():
        rank[key] += min(len(job_words & words[key]), 5) + bool(DELIVERY_VERB.search(note)) + bool(IMPACT.search(note))
    ranked = sorted(records, key=lambda row: (-rank[row["id"]], -recency[row["id"]], note_order[row["id"]]))
    return brief, ranked


COUNT_NOUNS = r"users?|customers?|teams?|engineers?|developers?|services?|pipelines?|incidents?|requests?|regions?|applications?|tests?"
COUNT_AFTER = re.compile(r"(?<![\d.,$])([1-9]\d{0,2})(?!\d|[.,]\d|%)\s+(?:[a-z]+\s+){0,2}?(" + COUNT_NOUNS + r")\b", re.I)
COUNT_BEFORE = re.compile(r"\b(" + COUNT_NOUNS + r")\s+(?:by|from|to)\s+([1-9]\d{0,2})(?!\d|[.,]\d|%)", re.I)
SUPPORTING_ROLE = re.compile(r"\b(?:helped|assisted|supported|contributed|participated|one of the engineers)\b", re.I)
LEADERSHIP = re.compile(r"^(?:led|owned|spearheaded|directed|solely|oversaw|headed)\b", re.I)
LEAD_EVIDENCE = re.compile(r"\b(?:led|owned|spearheaded|directed|oversaw|headed|leadership)\b", re.I)


def specific_claim_issue(wording, evidence):
    if LEADERSHIP.search(wording) and SUPPORTING_ROLE.search(evidence) and not LEAD_EVIDENCE.search(evidence):
        return "The note describes a supporting role. Use a verb that reflects your contribution."
    expected = {}
    for number, noun in COUNT_AFTER.findall(evidence) + [(n, t) for t, n in COUNT_BEFORE.findall(evidence)]:
        expected.setdefault(number, set()).add(noun.casefold().rstrip("s"))
    for number, noun in COUNT_AFTER.findall(wording) + [(n, t) for t, n in COUNT_BEFORE.findall(wording)]:
        if number in expected and noun.casefold().rstrip("s") not in expected[number]:
            return f'The note uses {number} to count {", ".join(sorted(expected[number]))}. Check what the number measures.'
    return ""
