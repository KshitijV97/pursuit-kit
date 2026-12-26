"""Short-lived download capabilities for a single approved snapshot and format."""
import json
from time import time

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from app import UserError, resume_word
from hosted.layout import render_pdf
from hosted.connector import digest
from hosted.resumes import workspace
from hosted.store import Grant, OAuthClient, Run

LIFETIME = 300
MIME = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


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
