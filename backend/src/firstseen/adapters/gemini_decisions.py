"""Gemini Decisions API (`gemini-decision-2`, v1beta): narrow yes/no questions per message.

Answers come back as calibrated probabilities with a confidence; code decides what to do.
A second use reads a scanned page itself and confirms, digit for digit, each number the
OCR pass produced, so a misread cannot pass silently.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from typing import Any

from firstseen.adapters.gemini_client import RateLimiter, make_client, with_retries
from firstseen.application.ports import DecisionRequest, ModelUnavailableError, Usage
from firstseen.core.models import DecisionAnswer, MessageDecisions

MODEL_NAME = "gemini-decision-2"
QUESTION_SET = "payment-change-v1"
MAX_TEXT_CHARS = 12_000

QUESTIONS: dict[str, dict[str, Any]] = {
    "payment_related": {
        "type": "noul",
        "instructions": (
            "Is `text` about sending, receiving, changing or confirming money for a real-estate "
            "closing, such as a wire, payoff, seller proceeds or earnest money?"
        ),
    },
    "changes_payment": {
        "type": "noul",
        "instructions": (
            "Does `text` give new or changed bank account, routing number, beneficiary or "
            "wiring instructions, or say earlier payment details should no longer be used?"
        ),
        "criteria": {
            "true_description": "New, updated, corrected or replacement payment destination.",
            "false_description": "Repeats known details, or does not mention payment details.",
        },
    },
    "asks_contact": {
        "type": "noul",
        "instructions": (
            "Does `text` ask the reader to call, text or email a phone number or address given "
            "in `text` to confirm, verify or discuss payment details?"
        ),
    },
    "urgency": {
        "type": "noul",
        "instructions": (
            "Does `text` press the reader to act on a payment quickly, secretly, or without "
            "the usual checks?"
        ),
    },
}


def payload(request: DecisionRequest) -> str:
    return json.dumps(
        {"untrusted_subject": request.subject[:300], "text": request.text[:MAX_TEXT_CHARS]},
        ensure_ascii=False,
    )


def parse_answers(
    message_id: str, answers: Mapping[str, Any], tokens: int, source: str
) -> MessageDecisions:
    parsed: list[DecisionAnswer] = []
    for key in QUESTIONS:
        answer = answers.get(key)
        if answer is None or getattr(answer, "type", None) != "noul":
            raise ModelUnavailableError(f"decision answer missing for {key}")
        probability = getattr(answer, "noul", None)
        confidence = getattr(answer, "confidence", None)
        if not isinstance(probability, (int, float)) or not 0.0 <= probability <= 1.0:
            raise ModelUnavailableError(f"invalid probability for {key}")
        if not isinstance(confidence, (int, float)):
            confidence = max(probability, 1.0 - probability)
        parsed.append(
            DecisionAnswer(
                question=key,
                probability=float(probability),
                confidence=float(confidence),
                source=source,
            )
        )
    return MessageDecisions(message_id=message_id, answers=tuple(parsed), tokens=tokens)


def scan_questions(candidates: list[tuple[str, str, str]]) -> dict[str, dict[str, Any]]:
    """One question per OCR'd number: is it printed on the page exactly as read?"""
    label = {
        "phone": "phone number",
        "account_number": "bank account number",
        "routing_number": "bank routing number",
    }
    return {
        qid: {
            "type": "noul",
            "instructions": (
                f"Is a {label.get(kind, 'number')} printed on this page exactly {value}, with the "
                "same digits in the same order and no digit added or missing?"
            ),
        }
        for qid, kind, value in candidates
    }


class GeminiDecisions:
    def __init__(self, api_key: str, timeout_s: float = 15.0, rpm: int | None = 150) -> None:
        self._client = make_client(api_key, api_version="v1beta", timeout_ms=int(timeout_s * 1000))
        self._timeout_s = timeout_s
        self._limiter = RateLimiter(rpm)

    @property
    def source(self) -> str:
        return MODEL_NAME

    async def decide(self, request: DecisionRequest) -> tuple[MessageDecisions, Usage]:
        async def call() -> Any:
            return await self._client.aio.decisions.create(
                model=MODEL_NAME, input=payload(request), questions=QUESTIONS
            )

        result = await with_retries(
            call,
            what=f"decide {request.message_id}",
            deadline_s=self._timeout_s,
            limiter=self._limiter,
        )
        if result.answers is None:
            raise ModelUnavailableError("Decisions API returned no answers")
        tokens = (result.usage.total_input_tokens if result.usage else 0) or 0
        decisions = parse_answers(request.message_id, result.answers, tokens, MODEL_NAME)
        return decisions, Usage(model=MODEL_NAME, input_tokens=tokens, calls=1)

    async def confirm_scan(
        self, pdf: bytes, candidates: list[tuple[str, str, str]]
    ) -> tuple[dict[str, float], Usage]:
        if not candidates:
            return {}, Usage(model=MODEL_NAME)
        document = {
            "type": "document",
            "data": base64.b64encode(pdf).decode("ascii"),
            "mime_type": "application/pdf",
        }

        async def call() -> Any:
            return await self._client.aio.decisions.create(
                model=MODEL_NAME, input=[document], questions=scan_questions(candidates)
            )

        result = await with_retries(
            call, what="confirm scan", deadline_s=self._timeout_s * 2, limiter=self._limiter
        )
        answers = result.answers or {}
        probabilities: dict[str, float] = {}
        for qid, _, _ in candidates:
            answer = answers.get(qid)
            value = getattr(answer, "noul", None)
            probabilities[qid] = float(value) if isinstance(value, (int, float)) else 0.0
        tokens = (result.usage.total_input_tokens if result.usage else 0) or 0
        return probabilities, Usage(model=MODEL_NAME, input_tokens=tokens, calls=1)
