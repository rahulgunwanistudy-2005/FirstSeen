"""Interfaces the application needs from the outside world. Adapters implement these."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from firstseen.core.models import ExtractedItem, MessageDecisions, Segment


@dataclass(frozen=True, slots=True)
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    cached: bool = False


@dataclass(frozen=True, slots=True)
class Extraction:
    items: tuple[ExtractedItem, ...]
    usage: Usage
    rejected: tuple[ExtractedItem, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class Transcription:
    text: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class DecisionRequest:
    message_id: str
    subject: str
    text: str


class Extractor(Protocol):
    @property
    def model(self) -> str: ...

    async def extract(self, segment: Segment) -> Extraction: ...


class PageReader(Protocol):
    async def transcribe(self, image_png: bytes) -> Transcription: ...


class DecisionReader(Protocol):
    @property
    def source(self) -> str: ...

    async def decide(self, request: DecisionRequest) -> tuple[MessageDecisions, Usage]: ...


class ModelUnavailableError(RuntimeError):
    """A model call failed after retries. Callers fall back or route to human review."""
