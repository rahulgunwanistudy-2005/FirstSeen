"""Content-hash cache for model results. Same text, same prompt, same model: no new call."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Protocol

from firstseen.application.ports import (
    DecisionReader,
    DecisionRequest,
    Extraction,
    Extractor,
    ModelUnavailableError,
    Transcription,
    Usage,
)
from firstseen.core.models import ExtractedItem, MessageDecisions, Segment


class Cache(Protocol):
    def get(self, key: str) -> str | None: ...

    def put(self, key: str, value: str) -> None: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            return self._data.get(key)

    def put(self, key: str, value: str) -> None:
        with self._lock:
            self._data[key] = value


class JsonlCache:
    """Append-only JSONL file. Used to record model answers so the eval replays offline."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, str] = {}
        if path.exists():
            for line in path.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._data[row["key"]] = row["value"]

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def put(self, key: str, value: str) -> None:
        with self._lock:
            if self._data.get(key) == value:
                return
            self._data[key] = value
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a") as handle:
                handle.write(json.dumps({"key": key, "value": value}, sort_keys=True) + "\n")

    def __len__(self) -> int:
        return len(self._data)


def cache_key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _usage_dict(u: Usage) -> dict[str, object]:
    return {
        "model": u.model,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "calls": u.calls,
    }


def _usage_from(d: dict[str, object], cached: bool) -> Usage:
    return Usage(
        model=str(d["model"]),
        input_tokens=int(str(d["input_tokens"])),
        output_tokens=int(str(d["output_tokens"])),
        calls=int(str(d["calls"])),
        cached=cached,
    )


class CacheMissError(ModelUnavailableError):
    """Replay-only mode and the model answer was never recorded."""


class CachedExtractor:
    def __init__(self, inner: Extractor | None, cache: Cache, version: str, chain: str) -> None:
        self._inner = inner
        self._cache = cache
        self._version = version
        self._chain = chain

    @property
    def model(self) -> str:
        return self._inner.model if self._inner else self._chain

    def _key(self, kind: str, payload: str) -> str:
        return cache_key(kind, self._version, self._chain, payload)

    async def extract(self, segment: Segment) -> Extraction:
        key = self._key("extract", segment.text)
        hit = self._cache.get(key)
        if hit is not None:
            data = json.loads(hit)
            return Extraction(
                items=tuple(ExtractedItem.model_validate(i) for i in data["items"]),
                rejected=tuple(ExtractedItem.model_validate(i) for i in data["rejected"]),
                usage=_usage_from(data["usage"], cached=True),
            )
        if self._inner is None:
            raise CacheMissError(f"no recorded extraction for {segment.segment_id}")
        result = await self._inner.extract(segment)
        self._cache.put(
            key,
            json.dumps(
                {
                    "items": [i.model_dump(mode="json") for i in result.items],
                    "rejected": [i.model_dump(mode="json") for i in result.rejected],
                    "usage": _usage_dict(result.usage),
                },
                sort_keys=True,
            ),
        )
        return result

    async def transcribe(self, image_png: bytes, source_id: str) -> Transcription:
        key = self._key("ocr", source_id or hashlib.sha256(image_png).hexdigest())
        hit = self._cache.get(key)
        if hit is not None:
            data = json.loads(hit)
            return Transcription(text=data["text"], usage=_usage_from(data["usage"], cached=True))
        transcribe = getattr(self._inner, "transcribe", None)
        if transcribe is None:
            raise CacheMissError("no recorded transcription for page")
        result: Transcription = await transcribe(image_png, source_id)
        self._cache.put(
            key,
            json.dumps({"text": result.text, "usage": _usage_dict(result.usage)}, sort_keys=True),
        )
        return result


class CachedDecisions:
    def __init__(self, inner: DecisionReader | None, cache: Cache, version: str) -> None:
        self._inner = inner
        self._cache = cache
        self._version = version

    @property
    def source(self) -> str:
        return self._inner.source if self._inner else "replay"

    async def decide(self, request: DecisionRequest) -> tuple[MessageDecisions, Usage]:
        key = cache_key("decide", self._version, request.subject, request.text)
        hit = self._cache.get(key)
        if hit is not None:
            data = json.loads(hit)
            decisions = MessageDecisions.model_validate(data["decisions"]).model_copy(
                update={"message_id": request.message_id}
            )
            return decisions, _usage_from(data["usage"], cached=True)
        if self._inner is None:
            raise CacheMissError(f"no recorded decisions for {request.message_id}")
        decisions, usage = await self._inner.decide(request)
        self._cache.put(
            key,
            json.dumps(
                {"decisions": decisions.model_dump(mode="json"), "usage": _usage_dict(usage)},
                sort_keys=True,
            ),
        )
        return decisions, usage

    async def confirm_scan(
        self, pdf: bytes, candidates: list[tuple[str, str, str]]
    ) -> tuple[dict[str, float], Usage]:
        payload = hashlib.sha256(pdf).hexdigest() + json.dumps(candidates)
        key = cache_key("scan", self._version, payload)
        hit = self._cache.get(key)
        if hit is not None:
            data = json.loads(hit)
            return dict(data["probabilities"]), _usage_from(data["usage"], cached=True)
        confirm = getattr(self._inner, "confirm_scan", None)
        if confirm is None:
            raise CacheMissError("no recorded scan confirmation")
        probabilities, usage = await confirm(pdf, candidates)
        self._cache.put(
            key,
            json.dumps(
                {"probabilities": probabilities, "usage": _usage_dict(usage)}, sort_keys=True
            ),
        )
        return probabilities, usage
