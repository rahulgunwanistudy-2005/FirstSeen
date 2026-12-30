"""Hour-1 probe: does Gemini extraction match every phone, account and routing number exactly?

Reads eval/probe/fixtures, writes eval/probe/results.json. Needs GEMINI_API_KEY.
"""

from __future__ import annotations

import asyncio
import email
import hashlib
import json
import os
import time
from email import policy
from pathlib import Path

from firstseen.adapters.gemini_extract import GeminiExtractor
from firstseen.adapters.pdf import read_pdf
from firstseen.core.models import Channel, Location, Segment
from firstseen.core.normalize import identity
from firstseen.core.patterns import find_all

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"


def segments_for(path: Path, extractor: GeminiExtractor) -> list[tuple[Segment, bytes | None]]:
    data = path.read_bytes()
    if path.suffix == ".eml":
        msg = email.message_from_bytes(data, policy=policy.default)
        body = msg.get_body(preferencelist=("plain",))
        text = body.get_content() if body else ""
        seg = Segment(
            segment_id=path.stem,
            location=Location(message_id=path.stem),
            channel=Channel.EMAIL_BODY,
            text=text,
            content_hash=hashlib.sha256(text.encode()).hexdigest(),
        )
        return [(seg, None)]
    out: list[tuple[Segment, bytes | None]] = []
    for page in read_pdf(data):
        seg = Segment(
            segment_id=f"{path.stem}-p{page.number}",
            location=Location(message_id=path.stem, attachment=path.name, page=page.number),
            channel=Channel.ATTACHMENT_SCAN if page.scanned else Channel.ATTACHMENT_TEXT,
            text=page.text,
            content_hash=hashlib.sha256(page.text.encode()).hexdigest(),
        )
        out.append((seg, page.image_png))
    return out


async def main() -> None:
    model = os.environ.get("GEMINI_EXTRACT_MODEL", "gemini-3.8-flash")
    extractor = GeminiExtractor(os.environ["GEMINI_API_KEY"], model)
    truth: dict[str, list[str]] = json.loads((FIXTURES / "truth.json").read_text())
    rows = []
    for name, expected in truth.items():
        path = FIXTURES / name
        started = time.perf_counter()
        model_keys: set[str] = set()
        pattern_keys: set[str] = set()
        rejected = 0
        tokens = 0
        scanned = False
        for seg, image in segments_for(path, extractor):
            if image is not None:
                scanned = True
                transcription = await extractor.transcribe(image)
                tokens += transcription.usage.input_tokens + transcription.usage.output_tokens
                seg = seg.model_copy(update={"text": transcription.text})
            result = await extractor.extract(seg)
            tokens += result.usage.input_tokens + result.usage.output_tokens
            rejected += len(result.rejected)
            for item in result.items:
                ident = identity(item.kind, item.value)
                if ident and not ident[0].startswith("beneficiary:"):
                    model_keys.add(ident[0])
            for item in find_all(seg.text):
                ident = identity(item.kind, item.value)
                if ident:
                    pattern_keys.add(ident[0])
        want = set(expected)
        rows.append(
            {
                "file": name,
                "scanned": scanned,
                "expected": sorted(want),
                "model": sorted(model_keys),
                "model_exact": model_keys == want,
                "pattern": sorted(pattern_keys),
                "pattern_exact": pattern_keys == want,
                "union_exact": (model_keys | pattern_keys) == want,
                "rejected_ungrounded": rejected,
                "tokens": tokens,
                "seconds": round(time.perf_counter() - started, 2),
            }
        )
        print(f"{name:32} model={'OK ' if model_keys == want else 'BAD'} "
              f"pattern={'OK ' if pattern_keys == want else 'BAD'} "
              f"missing={sorted(want - model_keys)} extra={sorted(model_keys - want)}")
    summary = {
        "model": model,
        "documents": len(rows),
        "model_exact": sum(r["model_exact"] for r in rows),
        "pattern_exact": sum(r["pattern_exact"] for r in rows),
        "union_exact": sum(r["union_exact"] for r in rows),
        "total_tokens": sum(r["tokens"] for r in rows),
        "rows": rows,
    }
    (HERE / "results.json").write_text(json.dumps(summary, indent=2) + "\n")
    print({k: v for k, v in summary.items() if k != "rows"})


if __name__ == "__main__":
    asyncio.run(main())
