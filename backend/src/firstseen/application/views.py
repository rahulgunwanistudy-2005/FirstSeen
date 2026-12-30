"""Serialise an Analysis into the JSON the API and the evidence packet read."""

from __future__ import annotations

from typing import Any

from firstseen.application.cost import summarize
from firstseen.application.pipeline import Analysis
from firstseen.core.ledger import ContactStatus
from firstseen.core.models import Channel
from firstseen.core.policy import FindingLevel

VIEW_VERSION = 3


def _cost(analysis: Analysis) -> dict[str, Any]:
    report = summarize(analysis.usages)
    return {
        "usd": round(report.usd, 6),
        "tokens": report.tokens,
        "calls": report.calls,
        "cached_calls": report.cached_calls,
        "lines": [
            {
                "model": line.model,
                "calls": line.calls,
                "input_tokens": line.input_tokens,
                "output_tokens": line.output_tokens,
                "usd": line.usd,
                "priced": line.priced,
            }
            for line in report.lines
        ],
    }


def history_check(previous: list[dict[str, Any]], current: list[dict[str, Any]]) -> str:
    """Compare the stored chain with the rebuilt one.

    `appended`: old history intact, new events added. `rewritten`: an event already on
    record changed or moved, for example a message dated earlier than ones already
    recorded was added afterwards. `new`: nothing was stored before.
    """
    if not previous:
        return "new"
    if len(current) < len(previous):
        return "rewritten"
    for old, new in zip(previous, current, strict=False):
        if old.get("hash") != new.get("hash"):
            return "rewritten"
    return "appended" if len(current) > len(previous) else "unchanged"


def analysis_view(analysis: Analysis, history: str = "new") -> dict[str, Any]:
    ledger = analysis.ledger
    status_by_key = {c.key: c.status.value for c in ledger.contacts}
    level_by_key = {f.key: f.level.value for f in analysis.verdict.findings}
    decisions = {
        mid: {
            a.question: {
                "probability": round(a.probability, 4),
                "confidence": round(a.confidence, 4),
                "source": a.source,
            }
            for a in d.answers
        }
        for mid, d in analysis.decisions.items()
    }
    header_by_message: dict[str, list[dict[str, str]]] = {}
    for h in analysis.header_findings:
        header_by_message.setdefault(h.message_id, []).append(
            {"signal": h.signal.value, "detail": h.detail}
        )

    messages = []
    for m in analysis.messages:
        segments = []
        for seg in analysis.segments:
            if seg.message_id != m.message_id:
                continue
            segments.append(
                {
                    "segment_id": seg.segment.segment_id,
                    "channel": seg.segment.channel.value,
                    "location": seg.segment.location.label(),
                    "text": seg.segment.text,
                    "rejected_items": seg.rejected,
                    "scan_confidence": {k: round(v, 4) for k, v in seg.scan_confidence.items()},
                    "highlights": [
                        {
                            "start": h.start,
                            "end": h.end,
                            "key": h.key,
                            "kind": h.kind.value,
                            "status": status_by_key.get(h.key, "unknown"),
                            "level": level_by_key.get(h.key),
                        }
                        for h in sorted(seg.highlights, key=lambda h: h.start)
                    ],
                    "items": [i.model_dump(mode="json") for i in seg.items],
                }
            )
        segments.sort(
            key=lambda s: (
                s["channel"] == Channel.EMAIL_QUOTED.value,
                s["channel"] != Channel.EMAIL_BODY.value,
            )
        )
        messages.append(
            {
                "message_id": m.message_id,
                "date": m.date.isoformat(),
                "sender_name": m.sender_name,
                "sender_address": m.sender_address,
                "reply_to": m.reply_to,
                "subject": m.subject,
                "auth": m.auth.model_dump(mode="json"),
                "attachments": [a.filename for a in m.attachments],
                "header_findings": header_by_message.get(m.message_id, []),
                "decisions": decisions.get(m.message_id),
                "segments": segments,
            }
        )

    verdict = analysis.verdict.model_dump(mode="json")
    return {
        "view_version": VIEW_VERSION,
        "file": analysis.file.model_dump(mode="json"),
        "verdict": verdict,
        "review_items": [f for f in verdict["findings"] if f["level"] == FindingLevel.REVIEW.value],
        "messages": messages,
        "ledger": {
            "events": [e.model_dump(mode="json") for e in ledger.events],
            "contacts": [c.model_dump(mode="json") for c in ledger.contacts],
            "head": ledger.head_hash,
            "chain_ok": analysis.chain_ok,
            "history": history,
            "new_contacts": sum(c.status is ContactStatus.NEW for c in ledger.contacts),
        },
        "cost": _cost(analysis),
        "warnings": analysis.warnings,
    }
