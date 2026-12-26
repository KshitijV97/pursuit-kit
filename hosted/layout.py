"""Measure the actual Letter PDF and share its section break with Word."""
from html import escape
from io import BytesIO

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from app import resume_groups, safe_link

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))


def render_pdf(run):
    plan = run.get("layout", {})
    return build(run, plan.get("compact", False), plan.get("break_before"))[0]


def measure(run):
    for compact in (False, True):
        _, pages, boundary, capacity = build(run, compact, balance=True)
        if pages <= 2:
            break
    return {"pdf_pages": pages, "break_before": boundary, "compact": compact,
            "room_for_more_evidence": capacity,
            "warning": "Shorten the draft before approval." if pages > 2 else ""}


def build(run, compact, boundary=None, *, balance=False):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=letter, title="Resume", leftMargin=41, rightMargin=41,
                            topMargin=41, bottomMargin=41)
    story = []
    starts = {}
    modern = balance or "layout" in run

    def link(label, url):
        return f'<a href="{escape(safe_link(url))}" underline="1">{escape(label)}</a>'

    def line(markup, size=10, *, heading=False, before=0, bullet=False, keep=False):
        if compact:
            size *= .95
        color = "#155889" if heading and before == 7 else "#152942"
        style = ParagraphStyle("resume", fontName="VeraBold" if heading else "Vera", fontSize=size,
                               textColor=color if modern else "#000000", leading=size * (1.21 if compact else 1.3),
                               spaceBefore=before, spaceAfter=2 if compact else 3,
                               keepWithNext=heading or keep, leftIndent=13 if bullet else 0,
                               bulletFontName="Vera", bulletFontSize=9, allowOrphans=0, allowWidows=0)
        story.append(Paragraph(markup, style, bulletText="•" if bullet else None))

    profile = run["contact"]
    line(escape(profile["name"]), 21, heading=True)
    contact = [escape(profile["contact"])]
    for key, label in (("linkedin", "LinkedIn"), ("portfolio", "Portfolio"), ("github", "GitHub")):
        if profile.get(key):
            contact.append(link(label, profile[key]))
    line(" · ".join(filter(None, contact)), keep=True)
    for section, entries in resume_groups(run).items():
        starts[section] = len(story)
        line(escape(section), 13, heading=True, before=7)
        for heading, bullets in entries.items():
            title = (bullets[0].get("display_title") or heading).replace(" — ", " · ")
            links = bullets[0].get("project_links", [])
            website = next((item["url"] for item in links if item["label"] == "Website"), "")
            extra = [link(item["label"] if modern else item["url"], item["url"])
                     for item in links if not title or item["url"] != website]
            if title:
                label = link(title, website) if website else escape(title)
                if modern and extra:
                    label += " · " + " · ".join(extra)
                    extra = []
                line(label, 10.5, heading=True, before=4)
            if extra:
                line(" · ".join(extra), 9, keep=True)
            for bullet in bullets:
                line(escape(bullet["text"]), bullet=True)

    capacity = False
    if balance:
        # ReportLab collapses adjacent margins and insets each frame by six points.
        heights = [0]
        previous = 0
        for paragraph in story:
            height = paragraph.wrap(doc.width - 12, doc.height)[1]
            heights.append(heights[-1] + height + max(previous, paragraph.getSpaceBefore()))
            previous = paragraph.getSpaceAfter()
        total = heights[-1]
        limit = doc.height - 12
        capacity = total < 1.65 * limit
        if total > limit:
            options = [(abs(total - 2 * heights[i]), section) for section, i in starts.items()
                       if max(heights[i], total - heights[i]) <= limit - 4]
            if options:
                preferred = run.get("preferred_break")
                boundary = preferred if any(s == preferred for _, s in options) else min(options)[1]
    if boundary in starts:
        story.insert(starts[boundary], PageBreak())

    def footer(canvas, doc):
        if modern:
            canvas.saveState()
            canvas.setFillColorRGB(.15, .32, .48)
            canvas.setFont("Vera", 8)
            canvas.drawRightString(565, 24, f"Page {doc.page}")
            canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue(), doc.page, boundary, capacity
