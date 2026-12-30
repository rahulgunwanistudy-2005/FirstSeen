"""Small builders for tests. Fictional names and 555-01xx numbers only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from firstseen.core.ingest import parse_eml
from firstseen.core.models import (
    AnchorContact,
    ClosingFile,
    ContactKind,
    Message,
    Party,
    Verification,
)

OPENED = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
TITLE = "cedarlinetitle.example"


def eml(
    body: str,
    *,
    sender: str = "Grant Holloway <grant@pinecrestmail.example>",
    subject: str = "RE: 1418 Alder Ct",
    day: int = 2,
    auth: str | None = "mx.example; spf=pass; dkim=pass header.d=pinecrestmail.example; dmarc=pass",
    reply_to: str | None = None,
    message_id: str | None = None,
    attachments: list[tuple[str, bytes]] | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = f"Maya Ortiz <maya@{TITLE}>"
    msg["Subject"] = subject
    msg["Date"] = (OPENED + timedelta(days=day)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    if message_id:
        msg["Message-ID"] = message_id
    if auth:
        msg["Authentication-Results"] = auth
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    for name, data in attachments or []:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return bytes(msg)


def message(body: str, **kwargs: object) -> Message:
    return parse_eml(eml(body, **kwargs))  # type: ignore[arg-type]


def closing_file(verifications: tuple[Verification, ...] = ()) -> ClosingFile:
    return ClosingFile(
        file_id="26-0418",
        property_address="1418 Alder Ct, Houston TX",
        opened_at=OPENED,
        officer="maya@cedarlinetitle.example",
        internal_domains=(TITLE,),
        known_domains=("pinecrestmail.example", "northgateagents.example"),
        anchors=(
            AnchorContact(
                kind=ContactKind.PHONE,
                value="(713) 555-0142",
                party=Party.TITLE_COMPANY,
                party_name="Cedarline Title",
            ),
            AnchorContact(
                kind=ContactKind.PHONE,
                value="(281) 555-0110",
                party=Party.SELLER,
                party_name="Grant Holloway",
            ),
            AnchorContact(
                kind=ContactKind.ACCOUNT,
                value="004512338870",
                party=Party.SELLER,
                party_name="Grant Holloway",
            ),
            AnchorContact(
                kind=ContactKind.ROUTING,
                value="531000016",
                party=Party.SELLER,
                party_name="Grant Holloway",
            ),
        ),
        verifications=verifications,
    )


def verification(
    value: str, via: str, kind: ContactKind = ContactKind.ACCOUNT, day: int = 5
) -> Verification:
    return Verification(
        kind=kind,
        value=value,
        verified_via=via,
        method="Called seller",
        by="maya@cedarlinetitle.example",
        at=OPENED + timedelta(days=day),
    )
