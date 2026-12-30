"""Runs the demo files through the live pipeline once and records every model answer.

The API loads this JSONL into its cache on boot, so the deployed demo never depends on a
live model call. Run: uv run python scripts/record_demo_cache.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from firstseen.api.service import split_upload
from firstseen.application.cache import JsonlCache
from firstseen.application.pipeline import analyze
from firstseen.bootstrap import build_deps
from firstseen.config import Settings
from firstseen.core.ingest import parse_eml, thread_order
from firstseen.core.models import ClosingFile

DATA = Path(__file__).resolve().parents[1] / "src" / "firstseen" / "demo" / "data"


async def main() -> None:
    cache = JsonlCache(DATA / "model_cache.jsonl")
    deps = build_deps(Settings(), cache)
    for folder in sorted(p for p in (DATA / "files").iterdir() if p.is_dir()):
        file = ClosingFile.model_validate_json((folder / "file.json").read_text())
        raws = split_upload("thread.mbox", (folder / "thread.mbox").read_bytes())
        messages = thread_order([parse_eml(r) for r in raws])
        analysis = await analyze(file, messages, deps)
        print(file.file_id, analysis.verdict.status.value, analysis.verdict.headline)
        for w in analysis.warnings:
            print("   warning:", w)
        for f in analysis.verdict.findings:
            print("   ", f.level.value, f.key, f.confidence)
    print(f"{len(cache)} cached answers")


if __name__ == "__main__":
    asyncio.run(main())
