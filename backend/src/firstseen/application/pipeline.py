"""Analyse one closing file: ingest -> read -> normalise -> ledger -> decide.

The model reads (extraction, transcription, narrow decisions); deterministic code owns
the ledger and the verdict. A model failure degrades to the pattern reader and to human
review; it never clears a wire.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field

from firstseen.application.ports import (
    DecisionReader,
    DecisionRequest,
    DocumentReader,
    Extractor,
    ModelUnavailableError,
    PageContent,
    PageReader,
    ScanConfirmer,
    Usage,
)
from firstseen.core.forensics import HeaderFinding, inspect_thread
from firstseen.core.ingest import sha256, split_quoted
from firstseen.core.ledger import ContactStatus, Ledger, build_ledger, verify_chain
from firstseen.core.models import (
    IDENTITY_KINDS,
    AuthVerdict,
    Channel,
    ClosingFile,
    ContactKind,
    ExtractedItem,
    Location,
    Mention,
    Message,
    MessageDecisions,
    Origin,
    Purpose,
    Segment,
)
from firstseen.core.normalize import digits, identity
from firstseen.core.patterns import find_all
from firstseen.core.policy import DEFAULT_THRESHOLDS, Thresholds, Verdict, evaluate

log = logging.getLogger(__name__)
MAX_CONCURRENT_MODEL_CALLS = 4
_SCAN_KINDS = frozenset({ContactKind.PHONE, ContactKind.ACCOUNT, ContactKind.ROUTING})


@dataclass
class Deps:
    extractor: Extractor
    page_reader: PageReader | None
    decisions: DecisionReader | None
    scan_confirmer: ScanConfirmer | None
    read_document: DocumentReader
    thresholds: Thresholds = DEFAULT_THRESHOLDS


@dataclass(frozen=True, slots=True)
class Highlight:
    start: int
    end: int
    key: str
    kind: ContactKind


@dataclass
class SegmentResult:
    segment: Segment
    message_id: str
    items: list[ExtractedItem]
    highlights: list[Highlight]
    rejected: int = 0
    scan_confidence: dict[str, float] = field(default_factory=dict)


@dataclass
class Analysis:
    file: ClosingFile
    messages: list[Message]
    segments: list[SegmentResult]
    mentions: list[Mention]
    ledger: Ledger
    chain_ok: bool
    header_findings: list[HeaderFinding]
    decisions: dict[str, MessageDecisions]
    verdict: Verdict
    usages: list[Usage]
    warnings: list[str]


def locate(text: str, item: ExtractedItem) -> tuple[int, int] | None:
    start = text.find(item.value)
    if start >= 0:
        return start, start + len(item.value)
    d = digits(item.value)
    if d and item.kind in {ContactKind.PHONE, ContactKind.ACCOUNT, ContactKind.ROUTING}:
        pattern = r"\D{0,3}".join(re.escape(c) for c in d)
        match = re.search(pattern, text)
        if match:
            return match.start(), match.end()
    lowered = text.casefold().find(item.value.casefold())
    return (lowered, lowered + len(item.value)) if lowered >= 0 else None


def merge_items(
    model_items: list[ExtractedItem], pattern_items: list[ExtractedItem]
) -> list[ExtractedItem]:
    """Union of model and pattern readings, one item per identity key per segment."""
    merged: dict[str, ExtractedItem] = {}
    others: list[ExtractedItem] = []
    for item in model_items:
        ident = identity(item.kind, item.value)
        if ident is None:
            others.append(item)
            continue
        current = merged.get(ident[0])
        if current is None or (
            item.purpose is Purpose.CALLBACK and current.purpose is not Purpose.CALLBACK
        ):
            merged[ident[0]] = item
    for item in pattern_items:
        ident = identity(item.kind, item.value)
        if ident is None:
            continue
        current = merged.get(ident[0])
        if current is None:
            merged[ident[0]] = item
            continue
        purpose = current.purpose
        if item.purpose is Purpose.CALLBACK and purpose in {Purpose.NONE, Purpose.GENERAL}:
            purpose = Purpose.CALLBACK
        merged[ident[0]] = current.model_copy(update={"origin": Origin.BOTH, "purpose": purpose})
    return [*merged.values(), *others]


def internal_message_ids(file: ClosingFile, messages: list[Message]) -> frozenset[str]:
    internal = {d.casefold() for d in file.internal_domains}
    trusted = set()
    for m in messages:
        failed = AuthVerdict.FAIL in {m.auth.spf, m.auth.dkim, m.auth.dmarc}
        if m.sender_domain in internal and not failed:
            trusted.add(m.message_id)
    return frozenset(trusted)


class _Run:
    def __init__(self, deps: Deps) -> None:
        self.deps = deps
        self.usages: list[Usage] = []
        self.warnings: list[str] = []
        self.unreadable: list[str] = []
        self.gate = asyncio.Semaphore(MAX_CONCURRENT_MODEL_CALLS)

    async def read_segment(self, segment: Segment, message_id: str) -> SegmentResult:
        pattern_items = find_all(segment.text)
        model_items: list[ExtractedItem] = []
        rejected = 0
        if segment.channel is not Channel.EMAIL_QUOTED:
            try:
                async with self.gate:
                    extraction = await self.deps.extractor.extract(segment)
                model_items = list(extraction.items)
                rejected = len(extraction.rejected)
                self.usages.append(extraction.usage)
            except ModelUnavailableError as exc:
                self.warnings.append(
                    f"Extraction model unavailable for {segment.location.label()} "
                    f"({exc}); the pattern reader alone covered it."
                )
        items = merge_items(model_items, pattern_items)
        highlights = []
        for item in items:
            ident = identity(item.kind, item.value)
            span = locate(segment.text, item)
            if ident and span:
                highlights.append(Highlight(span[0], span[1], ident[0], item.kind))
        return SegmentResult(segment, message_id, items, highlights, rejected)

    async def segments_for(self, message: Message) -> list[tuple[Segment, bytes | None]]:
        out: list[tuple[Segment, bytes | None]] = []
        _, quoted = split_quoted(message.body)
        for channel, text in (
            (Channel.EMAIL_BODY, message.new_text),
            (Channel.EMAIL_QUOTED, quoted),
        ):
            if text.strip():
                out.append(
                    (
                        Segment(
                            segment_id=f"{message.content_hash[:12]}-{channel.value}",
                            location=Location(message_id=message.message_id),
                            channel=channel,
                            text=text,
                            content_hash=sha256(text),
                        ),
                        None,
                    )
                )
        for attachment in message.attachments:
            if (
                attachment.content_type != "application/pdf"
                and not attachment.filename.lower().endswith(".pdf")
            ):
                continue
            try:
                pages = self.deps.read_document(attachment.data)
            except ValueError as exc:
                self.unreadable.append(f"{attachment.filename}: {exc}")
                continue
            for page in pages:
                text = page.text
                channel = Channel.ATTACHMENT_TEXT
                if page.image_png is not None:
                    channel = Channel.ATTACHMENT_SCAN
                    read = await self.transcribe(page, attachment.filename)
                    if read is None:
                        continue
                    text = read
                out.append(
                    (
                        Segment(
                            segment_id=f"{attachment.content_hash[:12]}-p{page.number}",
                            location=Location(
                                message_id=message.message_id,
                                attachment=attachment.filename,
                                page=page.number,
                            ),
                            channel=channel,
                            text=text,
                            content_hash=sha256(text),
                        ),
                        attachment.data if page.image_png is not None else None,
                    )
                )
        return out

    async def transcribe(self, page: PageContent, filename: str) -> str | None:
        if self.deps.page_reader is None or page.image_png is None:
            self.unreadable.append(f"{filename} page {page.number}: scanned, no reader configured")
            return None
        try:
            async with self.gate:
                result = await self.deps.page_reader.transcribe(page.image_png, page.source_id)
        except ModelUnavailableError as exc:
            self.unreadable.append(f"{filename} page {page.number}: scan could not be read ({exc})")
            return None
        self.usages.append(result.usage)
        return result.text

    async def confirm_scans(
        self, results: list[tuple[SegmentResult, bytes | None]]
    ) -> frozenset[str]:
        unconfirmed: set[str] = set()
        confirmer = self.deps.scan_confirmer
        for result, pdf in results:
            if pdf is None:
                continue
            candidates: list[tuple[str, str, str]] = []
            keys: dict[str, str] = {}
            for index, item in enumerate(result.items):
                ident = identity(item.kind, item.value)
                if item.kind in _SCAN_KINDS and ident:
                    qid = f"n{index}"
                    candidates.append((qid, item.kind.value, item.value))
                    keys[qid] = ident[0]
            if not candidates:
                continue
            if confirmer is None:
                unconfirmed.update(keys.values())
                continue
            try:
                async with self.gate:
                    probabilities, usage = await confirmer.confirm_scan(pdf, candidates)
                self.usages.append(usage)
            except ModelUnavailableError as exc:
                self.warnings.append(f"Scan confirmation unavailable ({exc}).")
                unconfirmed.update(keys.values())
                continue
            for qid, key in keys.items():
                p = probabilities.get(qid, 0.0)
                result.scan_confidence[key] = p
                if p < self.deps.thresholds.scan_confirm:
                    unconfirmed.add(key)
        return frozenset(unconfirmed)

    async def decide(
        self,
        messages: list[Message],
        ledger: Ledger,
        mentions: list[Mention],
        segments: list[SegmentResult],
    ) -> dict[str, MessageDecisions]:
        reader = self.deps.decisions
        if reader is None:
            return {}
        new_keys = {c.key for c in ledger.contacts if c.status is ContactStatus.NEW}
        wanted = {m.location.message_id for m in mentions if m.key in new_keys}
        texts: dict[str, list[str]] = {}
        for result in segments:
            if result.segment.channel is not Channel.EMAIL_QUOTED:
                texts.setdefault(result.message_id, []).append(result.segment.text)
        out: dict[str, MessageDecisions] = {}

        async def one(message: Message) -> None:
            request = DecisionRequest(
                message.message_id, message.subject, "\n\n".join(texts.get(message.message_id, []))
            )
            try:
                async with self.gate:
                    decisions, usage = await reader.decide(request)
            except ModelUnavailableError as exc:
                self.warnings.append(
                    f"Decision model unavailable for one message ({exc}); "
                    "its new numbers go to human review."
                )
                return
            self.usages.append(usage)
            out[message.message_id] = decisions

        await asyncio.gather(*(one(m) for m in messages if m.message_id in wanted))
        return out


def build_mentions(messages: list[Message], segments: list[SegmentResult]) -> list[Mention]:
    by_id = {m.message_id: m for m in messages}
    order = {m.message_id: i for i, m in enumerate(messages)}
    mentions: list[Mention] = []
    for result in sorted(segments, key=lambda r: order[r.message_id]):
        message = by_id[result.message_id]
        for item in result.items:
            if item.kind not in IDENTITY_KINDS:
                continue
            ident = identity(item.kind, item.value)
            if ident is None:
                continue
            mentions.append(
                Mention(
                    key=ident[0],
                    kind=item.kind,
                    display=ident[1],
                    item=item,
                    location=result.segment.location,
                    channel=result.segment.channel,
                    at=message.date,
                    introduced_by=message.sender_address,
                    segment_id=result.segment.segment_id,
                )
            )
    return mentions


async def analyze(file: ClosingFile, messages: list[Message], deps: Deps) -> Analysis:
    run = _Run(deps)
    pairs: list[tuple[Segment, bytes | None, str]] = []
    for message in messages:
        for segment, pdf in await run.segments_for(message):
            pairs.append((segment, pdf, message.message_id))
    read = await asyncio.gather(*(run.read_segment(s, mid) for s, _, mid in pairs))
    with_pdf = list(zip(read, [pdf for _, pdf, _ in pairs], strict=True))
    unconfirmed = await run.confirm_scans(with_pdf)

    mentions = build_mentions(messages, read)
    internal = internal_message_ids(file, messages)
    ledger = build_ledger(file, mentions, internal)
    chain_ok = verify_chain(file.file_id, ledger.events)
    header_findings = inspect_thread(file, messages)
    decisions = await run.decide(messages, ledger, mentions, read)
    verdict = evaluate(
        file,
        ledger,
        mentions,
        decisions,
        header_findings,
        chain_ok,
        unconfirmed_scan_keys=unconfirmed,
        unreadable=tuple(run.unreadable),
        thresholds=deps.thresholds,
    )
    log.info(
        "file analysed",
        extra={
            "file_id": file.file_id,
            "status": verdict.status.value,
            "messages": len(messages),
            "mentions": len(mentions),
        },
    )
    return Analysis(
        file=file,
        messages=messages,
        segments=read,
        mentions=mentions,
        ledger=ledger,
        chain_ok=chain_ok,
        header_findings=header_findings,
        decisions=decisions,
        verdict=verdict,
        usages=run.usages,
        warnings=run.warnings,
    )
