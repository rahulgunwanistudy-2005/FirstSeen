"""Wire release policy. Deterministic: the ledger and these rules decide, never a model alone.

A wire is held when any payment-critical contact in the thread is new to the file. Model
answers only decide whether a new phone number is payment-critical; when they are
missing or unsure, the number goes to a person instead of being waved through.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from firstseen.core.forensics import HeaderFinding
from firstseen.core.ledger import TRUSTED_STATUSES, ContactRecord, ContactStatus, Ledger
from firstseen.core.models import (
    AnchorContact,
    Channel,
    ClosingFile,
    ContactKind,
    Frozen,
    Mention,
    MessageDecisions,
    Party,
    Purpose,
)
from firstseen.core.normalize import INVALID_ROUTING_PREFIX, identity


class WireStatus(StrEnum):
    HOLD = "hold"
    REVIEW = "review"
    CLEAR = "clear"


class FindingLevel(StrEnum):
    HOLD = "hold"
    REVIEW = "review"
    NOTE = "note"


@dataclass(frozen=True, slots=True)
class Thresholds:
    yes: float = 0.5
    auto_confidence: float = 0.8
    scan_confirm: float = 0.9


DEFAULT_THRESHOLDS = Thresholds()
_ALWAYS_CRITICAL = frozenset({ContactKind.ACCOUNT, ContactKind.ROUTING})
_GOVERNING = ("changes_payment", "asks_contact")


class OnFile(Frozen):
    key: str
    display: str
    party_name: str


class Finding(Frozen):
    level: FindingLevel
    key: str
    kind: ContactKind
    display: str
    raw_value: str
    status: ContactStatus
    first_seen_at: datetime
    first_seen_message: str | None
    first_seen_location: str | None
    introduced_by: str
    channel: Channel
    quote: str | None
    reason: str
    action: str
    on_file: OnFile | None = None
    confidence: float | None = None


class Verdict(Frozen):
    file_id: str
    status: WireStatus
    headline: str
    findings: tuple[Finding, ...]
    header_signals: tuple[str, ...]
    unreadable: tuple[str, ...] = ()
    ledger_head: str
    chain_ok: bool


def _criticality(
    mention: Mention, decisions: MessageDecisions | None, t: Thresholds
) -> tuple[bool, float | None, bool]:
    """(payment-critical?, deciding confidence, uncertain?) for one mention."""
    if mention.kind in _ALWAYS_CRITICAL or mention.key.startswith(INVALID_ROUTING_PREFIX):
        return True, None, False
    if mention.kind is ContactKind.BENEFICIARY:
        # Names are fuzzy (initials, suffixes, trust wording); numbers are exact. A changed
        # payee always arrives with a changed account, and the account is what holds.
        return False, None, False
    if mention.kind is not ContactKind.PHONE:
        return False, None, False
    if mention.item.purpose is Purpose.CALLBACK:
        return True, None, False
    if decisions is None:
        return False, None, True
    governing = [a for q in _GOVERNING if (a := decisions.get(q)) is not None]
    if not governing:
        return False, None, True
    if any(a.probability >= t.yes for a in governing):
        top = max(governing, key=lambda a: a.probability)
        return True, top.confidence, False
    weakest = min(a.confidence for a in governing)
    return False, weakest, weakest < t.auto_confidence


def _on_file_counterpart(file: ClosingFile, mention: Mention) -> OnFile | None:
    def as_on_file(anchor: AnchorContact) -> OnFile | None:
        ident = identity(anchor.kind, anchor.value)
        return (
            OnFile(key=ident[0], display=ident[1], party_name=anchor.party_name) if ident else None
        )

    kind = ContactKind.ROUTING if mention.key.startswith(INVALID_ROUTING_PREFIX) else mention.kind
    same_kind = [a for a in file.anchors if a.kind is kind]
    party = mention.item.party
    for anchor in same_kind:
        if party is not Party.UNKNOWN and anchor.party is party:
            return as_on_file(anchor)
    return as_on_file(same_kind[0]) if same_kind else None


def _callback_anchor(file: ClosingFile, mention: Mention) -> OnFile | None:
    phones = [a for a in file.anchors if a.kind is ContactKind.PHONE]
    party = mention.item.party
    preferred = [a for a in phones if party is not Party.UNKNOWN and a.party is party]
    fallback = [a for a in phones if a.party in {Party.SELLER, Party.TITLE_COMPANY}]
    for anchor in [*preferred, *fallback, *phones]:
        ident = identity(anchor.kind, anchor.value)
        if ident:
            return OnFile(key=ident[0], display=ident[1], party_name=anchor.party_name)
    return None


def _reason(record: ContactRecord, mention: Mention, invalid: bool) -> str:
    where = f"{record.location} of the email from {record.introduced_by}"
    if record.channel is Channel.EMAIL_QUOTED:
        where = (
            f"quoted history of the email from {record.introduced_by}, which matches no "
            "earlier message in this file"
        )
    if invalid:
        return (
            f"Routing number {mention.item.value} fails the ABA checksum: a misread or "
            f"altered number, first in the {where}."
        )
    noun = {
        ContactKind.PHONE: "number",
        ContactKind.ACCOUNT: "account",
        ContactKind.ROUTING: "routing number",
        ContactKind.BENEFICIARY: "beneficiary",
    }.get(mention.kind, "detail")
    return f"This {noun} first appeared in the {where}. It is not on file for this closing."


def evaluate(
    file: ClosingFile,
    ledger: Ledger,
    mentions: list[Mention],
    decisions: dict[str, MessageDecisions],
    header_findings: list[HeaderFinding],
    chain_ok: bool,
    unconfirmed_scan_keys: frozenset[str] = frozenset(),
    unreadable: tuple[str, ...] = (),
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> Verdict:
    findings: dict[str, Finding] = {}
    resolutions = {r.key: r for r in file.review_resolutions}
    for mention in mentions:
        record = ledger.contact(mention.key)
        if record is None or record.status in TRUSTED_STATUSES:
            continue
        critical, confidence, uncertain = _criticality(
            mention, decisions.get(mention.location.message_id), thresholds
        )
        invalid = mention.key.startswith(INVALID_ROUTING_PREFIX)
        resolution = resolutions.get(mention.key)
        if critical:
            level = FindingLevel.HOLD
        elif resolution is not None:
            # A person answered the review question; their answer replaces the model's doubt.
            level = FindingLevel.HOLD if resolution.payment_contact else FindingLevel.NOTE
        elif uncertain or mention.key in unconfirmed_scan_keys:
            level = FindingLevel.REVIEW
        else:
            level = FindingLevel.NOTE
        previous = findings.get(mention.key)
        if previous is not None and _rank(previous.level) >= _rank(level):
            continue
        callback = _callback_anchor(file, mention)
        action = (
            f"Verify using the number on file: {callback.display} ({callback.party_name})."
            if callback
            else "Verify by a phone number obtained independently of this thread."
        )
        if level is FindingLevel.REVIEW:
            action = "A person should confirm whether this number is used for payment. " + action
        findings[mention.key] = Finding(
            level=level,
            key=mention.key,
            kind=mention.kind,
            display=record.display,
            raw_value=mention.item.value,
            status=record.status,
            first_seen_at=record.first_at,
            first_seen_message=record.message_id,
            first_seen_location=record.location,
            introduced_by=record.introduced_by,
            channel=record.channel,
            quote=record.quote,
            reason=_reason(record, mention, invalid),
            action=action,
            on_file=_on_file_counterpart(file, mention),
            confidence=confidence,
        )

    kind_order = {ContactKind.PHONE: 0, ContactKind.ACCOUNT: 1, ContactKind.ROUTING: 2}
    ordered = sorted(
        findings.values(),
        key=lambda f: (-_rank(f.level), f.first_seen_at, kind_order.get(f.kind, 3)),
    )
    if not chain_ok or any(f.level is FindingLevel.HOLD for f in ordered):
        status = WireStatus.HOLD
    elif any(f.level is FindingLevel.REVIEW for f in ordered) or unreadable:
        status = WireStatus.REVIEW
    else:
        status = WireStatus.CLEAR
    return Verdict(
        file_id=file.file_id,
        status=status,
        headline=_headline(status, ordered, chain_ok, unreadable),
        findings=tuple(ordered),
        header_signals=tuple(sorted({h.signal.value for h in header_findings})),
        ledger_head=ledger.head_hash,
        chain_ok=chain_ok,
    )


def _rank(level: FindingLevel) -> int:
    return {FindingLevel.NOTE: 0, FindingLevel.REVIEW: 1, FindingLevel.HOLD: 2}[level]


def _headline(
    status: WireStatus, findings: list[Finding], chain_ok: bool, unreadable: tuple[str, ...]
) -> str:
    if not chain_ok:
        return "Hold: the provenance record failed its integrity check."
    holds = [f for f in findings if f.level is FindingLevel.HOLD]
    if status is WireStatus.HOLD:
        phones = [f for f in holds if f.kind is ContactKind.PHONE]
        lead = phones[0] if phones else holds[0]
        others = len(holds) - 1
        more = (
            f" {others} more payment detail{'s' if others > 1 else ''} also new." if others else ""
        )
        if lead.kind is ContactKind.PHONE:
            return f"Hold: {lead.display} first appeared in this thread. Do not call it.{more}"
        return f"Hold: {lead.display} first appeared in this thread. Do not send to it.{more}"
    if status is WireStatus.REVIEW and unreadable and not findings:
        return f"Review: {len(unreadable)} attachment(s) could not be read; check them by hand."
    if status is WireStatus.REVIEW:
        return "Review: a new number needs a person to confirm it is not a payment contact."
    return "Clear: every payment contact traces to the file opening or a verified call."
