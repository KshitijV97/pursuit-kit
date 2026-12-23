"""Short-lived download capabilities for a single approved snapshot and format."""
from html import escape
from io import BytesIO
import json
from time import time

from cryptography.fernet import InvalidToken
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate
from sqlalchemy import select

from app import UserError, resume_groups, resume_word, safe_link
from hosted.connector import digest
from hosted.resumes import workspace
from hosted.store import Grant, OAuthClient, Run

LIFETIME = 300
MIME = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))


def render_pdf(run):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=letter, title="Resume", leftMargin=41, rightMargin=41,
                            topMargin=41, bottomMargin=41)
    story = []

    def link(label, url):
        return f'<a href="{escape(safe_link(url))}" underline="1">{escape(label)}</a>'

    def line(markup, size=10, *, heading=False, before=0, bullet=False, keep=False):
        style = ParagraphStyle("resume", fontName="VeraBold" if heading else "Vera", fontSize=size,
                               leading=size * 1.3, spaceBefore=before, spaceAfter=3,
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
        line(escape(section), 13, heading=True, before=7)
        for heading, bullets in entries.items():
            title = (bullets[0].get("display_title") or heading).replace(" — ", " · ")
            links = bullets[0].get("project_links", [])
            website = next((item["url"] for item in links if item["label"] == "Website"), "")
            if title:
                line(link(title, website) if website else escape(title), 10.5, heading=True, before=4)
            extra = [link(item["url"], item["url"]) for item in links if not title or item["url"] != website]
            if extra:
                line(" · ".join(extra), 9, keep=True)
            for bullet in bullets:
                line(escape(bullet["text"]), bullet=True)
    doc.build(story)
    return stream.getvalue()


def approved(db, owner, run_id, revision):
    workspace(db, owner, paid=True)
    row = db.scalar(select(Run).where(Run.id == run_id, Run.owner == owner))
    if not row or not row.document["approved"] or row.document["revision"] != revision:
        raise UserError("Review and approve this exact resume revision before exporting.")
    return row.document


def download_link(sessions, seal, origin, token, run_id, revision, fmt):
    with sessions() as db:
        approved(db, token.subject, run_id, revision)
    payload = {"resume_download": [digest(token.token), run_id, revision, fmt]}
    ticket = seal.encrypt(json.dumps(payload).encode()).decode()
    return {"download_url": origin + "/download/" + ticket, "filename": "resume." + fmt,
            "expires_at": min(int(time()) + LIFETIME, token.expires_at)}


def download_file(sessions, seal, callbacks, ticket):
    try:
        payload = json.loads(seal.decrypt_at_time(ticket.encode(), ttl=LIFETIME, current_time=int(time())))
    except (InvalidToken, ValueError):
        return None
    if not isinstance(payload, dict) or "resume_download" not in payload:
        return None
    access, run_id, revision, fmt = payload["resume_download"]
    with sessions() as db:
        grant = db.get(Grant, access)
        if not grant or grant.access_until <= time():
            return None
        client = db.get(OAuthClient, grant.client_id)
        if not client or client.configuration["redirect_uris"][0] not in callbacks:
            return None
        try:
            run = approved(db, grant.owner, run_id, revision)
        except UserError:
            return None
    return fmt, render_pdf(run) if fmt == "pdf" else resume_word(run)
