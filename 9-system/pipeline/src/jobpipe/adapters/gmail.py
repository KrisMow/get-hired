"""Thin Gmail adapter: the alert emails under one label of the alias inbox, and
the one email the pipeline sends (the daily digest, to the Candidate).

Live, it reads Gmail over IMAP with an app password (GMAIL_ADDRESS and
GMAIL_APP_PASSWORD in .env), so reading needs no OAuth app. It answers like a
recording: status 200 and a list of emails {id, from, to, subject, date, html};
401 when the login is refused, 404 when the label does not exist, 503 when Gmail
cannot be reached. It never marks
or moves an email; the local database remembers which ones were read.

`send` sends one email from GMAIL_ADDRESS over SMTP with the same app password:
status 200 and {"id": <Message-ID>}, 401 when the login is refused, 503 when
Gmail cannot be reached. A recording keeps every send it answers (send.calls.jsonl).
"""

from __future__ import annotations

import email
import imaplib
import smtplib
from datetime import date
from email.message import EmailMessage, Message
from email.policy import default
from email.utils import make_msgid, parsedate_to_datetime
from html import escape
from typing import Any

from jobpipe.adapters import ExternalService, Response

IMAP_HOST = "imap.gmail.com"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465


class LabelMissing(Exception):
    """The mailbox has no label of that name: a settings problem, not an outage."""


class Gmail(ExternalService):
    name = "gmail"
    kept = frozenset({"send"})

    def __init__(self, address: str | None, app_password: str | None) -> None:
        super().__init__(api_key=app_password)
        self.address = address

    def inbox(self, label: str, since: date) -> Response:
        return self.call("inbox", label=label, since=since)

    def send(self, to: list[str], subject: str, text: str, html: str) -> Response:
        return self.call("send", to=to, subject=subject, text=text, html=html)

    def live(self, request: str, **params: Any) -> Response:
        if request not in ("inbox", "send"):
            raise ValueError(f"gmail: unknown request {request}")
        if not self.address or not self.api_key:
            return Response(401, {"error": "GMAIL_ADDRESS or GMAIL_APP_PASSWORD missing in .env"})
        if request == "send":
            return self._send(**params)
        try:
            with imaplib.IMAP4_SSL(IMAP_HOST) as imap:
                try:
                    imap.login(self.address, self.api_key)
                except imaplib.IMAP4.error as refused:
                    return Response(401, {"error": f"Gmail refused the login: {refused}"})
                return Response(200, _read_label(imap, params["label"], params["since"]))
        except LabelMissing as missing:
            return Response(404, {"error": str(missing)})
        except (OSError, imaplib.IMAP4.error) as down:
            return Response(503, {"error": f"Gmail unreachable: {down}"})


    def _send(self, to: list[str], subject: str, text: str, html: str) -> Response:
        assert self.address and self.api_key
        message = EmailMessage()
        message["From"] = self.address
        message["To"] = ", ".join(to)
        message["Subject"] = subject
        message["Message-ID"] = make_msgid()
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        try:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
                try:
                    smtp.login(self.address, self.api_key)
                except smtplib.SMTPAuthenticationError as refused:
                    return Response(401, {"error": f"Gmail refused the login: {refused}"})
                smtp.send_message(message, to_addrs=to)
        except (OSError, smtplib.SMTPException) as down:
            return Response(503, {"error": f"Gmail unreachable: {down}"})
        return Response(200, {"id": message["Message-ID"]})


def _read_label(imap: imaplib.IMAP4_SSL, label: str, since: date) -> list[dict[str, str]]:
    status, _ = imap.select(f'"{label}"', readonly=True)
    if status != "OK":
        raise LabelMissing(f"label '{label}' not found")
    _, found = imap.search(None, "SINCE", since.strftime("%d-%b-%Y"))
    emails = []
    for number in found[0].split():
        _, parts = imap.fetch(number.decode(), "(BODY.PEEK[])")
        raw = next(part[1] for part in parts if isinstance(part, tuple))
        emails.append(_as_recording(email.message_from_bytes(raw, policy=default)))
    return emails


def _as_recording(message: Message) -> dict[str, str]:
    sent = message.get("Date")
    return {
        "id": str(message.get("Message-ID", "")).strip(),
        "from": str(message.get("From", "")),
        "to": str(message.get("To", "")),
        "subject": str(message.get("Subject", "")),
        "date": parsedate_to_datetime(sent).isoformat() if sent else "",
        "html": _html_of(message),
    }


def _html_of(message: Message) -> str:
    html = plain = None
    for part in message.walk():
        if part.get_content_maintype() == "multipart":
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if part.get_content_type() == "text/html" and html is None:
            html = text
        elif part.get_content_type() == "text/plain" and plain is None:
            plain = text
    if html is not None:
        return html
    return f"<pre>{escape(plain or '')}</pre>"

