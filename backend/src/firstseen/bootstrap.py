"""Composition root: builds the pipeline's dependencies from settings."""

from __future__ import annotations

from firstseen.adapters.gemini_decisions import QUESTION_SET, GeminiDecisions
from firstseen.adapters.gemini_extract import (
    OCR_PROMPT_VERSION,
    PROMPT_VERSION,
    GeminiExtractor,
)
from firstseen.adapters.pdf import read_pdf
from firstseen.application.cache import Cache, CachedDecisions, CachedExtractor
from firstseen.application.pipeline import Deps
from firstseen.config import Settings


def build_deps(settings: Settings, cache: Cache) -> Deps:
    """Live Gemini adapters behind the content-hash cache, or replay-only when no key."""
    extractor: GeminiExtractor | None = None
    decisions: GeminiDecisions | None = None
    if settings.live_models:
        extractor = GeminiExtractor(
            settings.gemini_api_key,
            settings.extract_model_chain,
            settings.ocr_model_chain,
            rpm=settings.extract_rpm,
        )
        if settings.decisions_enabled:
            decisions = GeminiDecisions(settings.gemini_api_key, rpm=settings.decisions_rpm)
    chain = ",".join(settings.extract_model_chain) + "|" + ",".join(settings.ocr_model_chain)
    cached_extractor = CachedExtractor(
        extractor, cache, f"{PROMPT_VERSION}+{OCR_PROMPT_VERSION}", chain
    )
    cached_decisions = CachedDecisions(decisions, cache, QUESTION_SET)
    return Deps(
        extractor=cached_extractor,
        page_reader=cached_extractor,
        decisions=cached_decisions if settings.decisions_enabled else None,
        scan_confirmer=cached_decisions if settings.decisions_enabled else None,
        read_document=read_pdf,
    )
