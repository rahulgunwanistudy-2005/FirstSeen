"""The provenance ledger: where every payment contact in a closing file first appeared.

An append-only, hash-chained event log rebuilt deterministically from the file's anchors,
the thread's mentions and the officer's out-of-band verifications. The same inputs always
produce the same chain, so re-ingest is idempotent and any edit to history is detectable.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum

from firstseen.core.models import (
    AnchorContact,
    Channel,
    ClosingFile,
    ContactKind,
    Frozen,
    Mention,
    Verification,
)
from firstseen.core.normalize import identity


class EventType(StrEnum):
    ANCHOR = "anchor_recorded"
    FIRST_SEEN = "first_seen"
    SEEN_AGAIN = "seen_again"
    VERIFIED = "verified_out_of_band"
    VERIFICATION_REJECTED = "verification_rejected"


class ContactStatus(StrEnum):
    ON_FILE = "on_file"
    VERIFIED = "verified"
    INTERNAL = "introduced_by_title_company"
    NEW = "new_to_file"


TRUSTED_STATUSES = frozenset(
    {ContactStatus.ON_FILE, ContactStatus.VERIFIED, ContactStatus.INTERNAL}
)


class LedgerEvent(Frozen):
    seq: int
    at: datetime
    type: EventType
    key: str
    kind: ContactKind
    display: str
    channel: Channel
    actor: str
    message_id: str | None = None
    location: str | None = None
    quote: str | None = None
    note: str = ""
    prev_hash: str
    hash: str


class ContactRecord(Frozen):
    key: str
    kind: ContactKind
    display: str
    status: ContactStatus
    first_seq: int
    first_at: datetime
    introduced_by: str
    channel: Channel
    message_id: str | None
    location: str | None
    quote: str | None
    sightings: int
    party_name: str = ""
    verified_via: str | None = None


class Ledger(Frozen):
    file_id: str
    events: tuple[LedgerEvent, ...]
    contacts: tuple[ContactRecord, ...]

    @property
    def head_hash(self) -> str:
        return self.events[-1].hash if self.events else genesis_hash(self.file_id)

    def contact(self, key: str) -> ContactRecord | None:
        return next((c for c in self.contacts if c.key == key), None)


def genesis_hash(file_id: str) -> str:
    return hashlib.sha256(f"firstseen:{file_id}".encode()).hexdigest()


def _event_hash(prev_hash: str, body: dict[str, object]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


def _body(event: LedgerEvent) -> dict[str, object]:
    return event.model_dump(mode="json", exclude={"hash"})


def verify_chain(file_id: str, events: tuple[LedgerEvent, ...] | list[LedgerEvent]) -> bool:
    prev = genesis_hash(file_id)
    for index, event in enumerate(events):
        if event.seq != index or event.prev_hash != prev:
            return False
        if _event_hash(prev, _body(event)) != event.hash:
            return False
        prev = event.hash
    return True


class _Builder:
    def __init__(self, file_id: str) -> None:
        self.file_id = file_id
        self.events: list[LedgerEvent] = []
        self.records: dict[str, ContactRecord] = {}

    def append(self, **fields: object) -> LedgerEvent:
        prev = self.events[-1].hash if self.events else genesis_hash(self.file_id)
        draft = LedgerEvent(seq=len(self.events), prev_hash=prev, hash="", **fields)
        event = draft.model_copy(update={"hash": _event_hash(prev, _body(draft))})
        self.events.append(event)
        return event


def _anchor_identity(anchor: AnchorContact) -> tuple[str, str] | None:
    return identity(anchor.kind, anchor.value)


def build_ledger(
    file: ClosingFile,
    mentions: list[Mention],
    internal_message_ids: frozenset[str] = frozenset(),
) -> Ledger:
    """Replay anchors, mentions and verifications in time order into a hash chain.

    `internal_message_ids` are messages sent by the title company's own authenticated
    domain; a contact whose first appearance is in one of them is trusted. Only the first
    appearance counts: the officer repeating a fraudster's number later does not launder it.
    """
    b = _Builder(file.file_id)

    for anchor in file.anchors:
        ident = _anchor_identity(anchor)
        if ident is None or ident[0] in b.records:
            continue
        key, display = ident
        event = b.append(
            at=file.opened_at,
            type=EventType.ANCHOR,
            key=key,
            kind=anchor.kind,
            display=display,
            channel=Channel.FILE_OPENING,
            actor=file.officer,
            note=f"{anchor.party.value}: {anchor.party_name}",
        )
        b.records[key] = ContactRecord(
            key=key,
            kind=anchor.kind,
            display=display,
            status=ContactStatus.ON_FILE,
            first_seq=event.seq,
            first_at=file.opened_at,
            introduced_by=file.officer,
            channel=Channel.FILE_OPENING,
            message_id=None,
            location="file opening",
            quote=None,
            sightings=0,
            party_name=anchor.party_name,
        )

    timeline: list[tuple[datetime, int, Mention | Verification]] = [
        (m.at, 0, m) for m in mentions
    ] + [(v.at, 1, v) for v in file.verifications]
    timeline.sort(key=lambda row: (row[0], row[1]))

    for _, _, entry in timeline:
        if isinstance(entry, Mention):
            _record_mention(b, entry, internal_message_ids)
        else:
            _record_verification(b, entry)

    return Ledger(file_id=file.file_id, events=tuple(b.events), contacts=tuple(b.records.values()))


def _record_mention(b: _Builder, m: Mention, internal: frozenset[str]) -> None:
    existing = b.records.get(m.key)
    common = {
        "at": m.at,
        "key": m.key,
        "kind": m.kind,
        "display": m.display,
        "channel": m.channel,
        "actor": m.introduced_by,
        "message_id": m.location.message_id,
        "location": m.location.label(),
        "quote": m.item.quote,
    }
    if existing is not None:
        b.append(type=EventType.SEEN_AGAIN, **common)
        b.records[m.key] = existing.model_copy(update={"sightings": existing.sightings + 1})
        return
    trusted = m.location.message_id in internal and m.channel is not Channel.OUT_OF_BAND
    event = b.append(type=EventType.FIRST_SEEN, note="internal" if trusted else "", **common)
    b.records[m.key] = ContactRecord(
        key=m.key,
        kind=m.kind,
        display=m.display,
        status=ContactStatus.INTERNAL if trusted else ContactStatus.NEW,
        first_seq=event.seq,
        first_at=m.at,
        introduced_by=m.introduced_by,
        channel=m.channel,
        message_id=m.location.message_id,
        location=m.location.label(),
        quote=m.item.quote,
        sightings=1,
        party_name=m.item.party_name,
    )


def _record_verification(b: _Builder, v: Verification) -> None:
    ident = identity(v.kind, v.value)
    via = identity(ContactKind.PHONE, v.verified_via)
    if ident is None:
        return
    key, display = ident
    via_record = b.records.get(via[0]) if via else None
    common = {
        "at": v.at,
        "key": key,
        "kind": v.kind,
        "display": display,
        "channel": Channel.OUT_OF_BAND,
        "actor": v.by,
    }
    if via_record is None or via_record.status is not ContactStatus.ON_FILE:
        reason = (
            f"Verified by calling {v.verified_via}, which is not a number recorded at file "
            "opening. A call to a number from the thread confirms nothing."
        )
        b.append(type=EventType.VERIFICATION_REJECTED, note=reason, **common)
        return
    b.append(
        type=EventType.VERIFIED,
        note=f"{v.method} via {via_record.display} (on file). {v.note}".strip(),
        **common,
    )
    existing = b.records.get(key)
    if existing is None:
        event_seq = b.events[-1].seq
        b.records[key] = ContactRecord(
            key=key,
            kind=v.kind,
            display=display,
            status=ContactStatus.VERIFIED,
            first_seq=event_seq,
            first_at=v.at,
            introduced_by=v.by,
            channel=Channel.OUT_OF_BAND,
            message_id=None,
            location="out-of-band call",
            quote=None,
            sightings=0,
            verified_via=via_record.display,
        )
    elif existing.status is ContactStatus.NEW:
        b.records[key] = existing.model_copy(
            update={"status": ContactStatus.VERIFIED, "verified_via": via_record.display}
        )
