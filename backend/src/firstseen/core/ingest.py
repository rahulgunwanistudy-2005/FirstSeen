"""Turn raw mail (.eml, .mbox, a pasted thread) into Messages. Pure: bytes in, data out.

Each message keeps its full body and, separately, the text it newly adds. Quoted history
never establishes where a contact first appeared, because a sender can forge it.
"""

from __future__ import annotations

import contextlib
import email
import hashlib
import html
import re
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

from firstseen.core.models import Attachment, AuthResults, AuthVerdict, Message

_QUOTE_MARKERS = (
    re.compile(r"^On .{4,200}wrote:\s*$", re.MULTILINE),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^-{2,}\s*Forwarded message\s*-{2,}\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^From: .+\n(Sent|Date): .+$", re.MULTILINE),
)
_AUTH_METHOD = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
_DKIM_DOMAIN = re.compile(r"header\.(?:d|i)=@?([\w.-]+)", re.IGNORECASE)
_PASTED_SPLIT = re.compile(r"(?m)^(?=From: .+\n(?:Sent|Date): )")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class IngestError(ValueError):
    pass


def sha256(data: bytes | str) -> str:
    raw = data.encode() if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


class _TextFromHtml(HTMLParser):
    _BREAKS = frozenset({"br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"})

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
        if tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
        if tag in self._BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextFromHtml()
    parser.feed(markup)
    text = html.unescape("".join(parser.parts))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_quoted(body: str) -> tuple[str, str]:
    """Split a body into (new text, quoted history)."""
    cut = len(body)
    for marker in _QUOTE_MARKERS:
        found = marker.search(body)
        if found and found.start() < cut:
            cut = found.start()
    head, tail = body[:cut], body[cut:]
    new_lines: list[str] = []
    quoted_lines: list[str] = []
    for line in head.splitlines():
        (quoted_lines if line.lstrip().startswith(">") else new_lines).append(line)
    new_text = "\n".join(new_lines).strip()
    quoted = "\n".join([*quoted_lines, tail]).strip()
    return new_text, quoted


def parse_auth_results(headers: list[str]) -> AuthResults:
    found: dict[str, AuthVerdict] = {}
    dkim_domain: str | None = None
    for header in headers:
        for method, result in _AUTH_METHOD.findall(header):
            key = method.lower()
            if key in found:
                continue
            try:
                found[key] = AuthVerdict(result.lower())
            except ValueError:
                found[key] = (
                    AuthVerdict.FAIL
                    if result.lower() in {"permerror", "temperror", "neutral", "policy"}
                    else AuthVerdict.UNKNOWN
                )
        if dkim_domain is None:
            match = _DKIM_DOMAIN.search(header)
            if match:
                dkim_domain = match.group(1).lower().lstrip("@")
    return AuthResults(
        spf=found.get("spf", AuthVerdict.UNKNOWN),
        dkim=found.get("dkim", AuthVerdict.UNKNOWN),
        dmarc=found.get("dmarc", AuthVerdict.UNKNOWN),
        dkim_domain=dkim_domain,
    )


def _body_text(msg: EmailMessage) -> str:
    plain = msg.get_body(preferencelist=("plain",))
    if plain is not None:
        return str(plain.get_content())
    rich = msg.get_body(preferencelist=("html",))
    if rich is not None:
        return html_to_text(str(rich.get_content()))
    return ""


def _attachments(msg: EmailMessage) -> tuple[Attachment, ...]:
    found: list[Attachment] = []
    for part in msg.iter_attachments():
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes) or not payload:
            continue
        found.append(
            Attachment(
                filename=part.get_filename() or "attachment",
                content_type=part.get_content_type(),
                content_hash=sha256(payload),
                data=payload,
            )
        )
    return tuple(found)


def _date(msg: EmailMessage) -> datetime:
    raw = msg.get("Date")
    if not raw:
        return _EPOCH
    try:
        parsed = parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return _EPOCH
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_eml(data: bytes) -> Message:
    if not data.strip():
        raise IngestError("empty message")
    msg = email.message_from_bytes(data, policy=policy.default)
    if not isinstance(msg, EmailMessage):
        raise IngestError("not an email message")
    name, address = parseaddr(str(msg.get("From", "")))
    if "@" not in address:
        raise IngestError("message has no sender address")
    reply_name, reply_address = parseaddr(str(msg.get("Reply-To", "")))
    del reply_name
    body = _body_text(msg)
    new_text, _ = split_quoted(body)
    content_hash = sha256(data)
    message_id = str(msg.get("Message-ID", "")).strip() or f"<{content_hash[:24]}@firstseen>"
    to = tuple(addr.lower() for _, addr in getaddresses([str(v) for v in msg.get_all("To", [])]))
    return Message(
        message_id=message_id,
        content_hash=content_hash,
        date=_date(msg),
        sender_name=name.strip(),
        sender_address=address.lower(),
        reply_to=reply_address.lower() if "@" in reply_address else None,
        to=to,
        subject=str(msg.get("Subject", "")).strip(),
        body=body,
        new_text=new_text,
        auth=parse_auth_results([str(h) for h in msg.get_all("Authentication-Results", [])]),
        attachments=_attachments(msg),
    )


def parse_mbox(data: bytes) -> list[Message]:
    chunks = re.split(rb"(?m)^From [^\n]*\n", data)
    return [parse_eml(chunk) for chunk in chunks if chunk.strip()]


def parse_pasted(text: str) -> list[Message]:
    """Split a thread pasted from a mail client on its `From:` / `Sent:` header blocks."""
    blocks = [b for b in _PASTED_SPLIT.split(text.strip()) if b.strip()]
    if not blocks:
        raise IngestError("nothing to read in the pasted text")
    messages: list[Message] = []
    for block in blocks:
        header_text, _, body = block.partition("\n\n")
        headers: dict[str, str] = {}
        for line in header_text.splitlines():
            key, sep, value = line.partition(":")
            if sep:
                headers[key.strip().lower()] = value.strip()
        if "from" not in headers:
            headers["from"] = "unknown@pasted.invalid"
            body = block
        fake = EmailMessage()
        fake["From"] = headers["from"]
        if "subject" in headers:
            fake["Subject"] = headers["subject"]
        when = headers.get("date") or headers.get("sent")
        if when:
            with contextlib.suppress(TypeError, ValueError):
                fake["Date"] = when
        fake.set_content(body)
        messages.append(parse_eml(bytes(fake)))
    return messages


def thread_order(messages: list[Message]) -> list[Message]:
    """Oldest first, de-duplicated by content hash so re-ingest is idempotent."""
    seen: set[str] = set()
    unique: list[Message] = []
    for message in sorted(messages, key=lambda m: (m.date, m.message_id)):
        if message.content_hash in seen:
            continue
        seen.add(message.content_hash)
        unique.append(message)
    return unique
