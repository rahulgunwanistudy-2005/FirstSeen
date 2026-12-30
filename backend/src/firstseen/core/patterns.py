"""Deterministic reader: finds phone, routing and account numbers without a model.

It runs on every segment beside the model. Anything it finds that the model did not
report is still added, so a model miss can never by itself release a wire.
"""

from __future__ import annotations

import re

import phonenumbers

from firstseen.core.models import ContactKind, ExtractedItem, Origin, Purpose
from firstseen.core.normalize import DEFAULT_REGION, digits

_NUMBER_RUN = re.compile(r"(?<![\w-])(\d[\d\- ]{2,22}\d)(?![\w-])")
_ROUTING_CUE = re.compile(r"\b(routing|aba|rtn|transit)\b", re.IGNORECASE)
_ACCOUNT_CUE = re.compile(r"\b(account|acct|a/c|acc)\b\.?\s*(no\.?|number|#)?", re.IGNORECASE)
_CALLBACK_CUE = re.compile(r"\b(call|confirm|verify|verification|reach)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n")
_CUE_WINDOW = 32


def _sentence_around(text: str, start: int, end: int) -> str:
    left = 0
    for m in _SENTENCE_END.finditer(text, 0, start):
        left = m.end()
    right_match = _SENTENCE_END.search(text, end)
    right = right_match.start() if right_match else len(text)
    return text[left:right].strip()


def find_phones(text: str) -> list[ExtractedItem]:
    items: list[ExtractedItem] = []
    matcher = phonenumbers.PhoneNumberMatcher(
        text, DEFAULT_REGION, leniency=phonenumbers.Leniency.POSSIBLE
    )
    for match in matcher:
        quote = _sentence_around(text, match.start, match.end)
        purpose = Purpose.CALLBACK if _CALLBACK_CUE.search(quote) else Purpose.NONE
        items.append(
            ExtractedItem(
                kind=ContactKind.PHONE,
                value=match.raw_string,
                quote=quote,
                purpose=purpose,
                origin=Origin.PATTERN,
            )
        )
    return items


def find_bank_numbers(text: str) -> list[ExtractedItem]:
    items: list[ExtractedItem] = []
    for match in _NUMBER_RUN.finditer(text):
        raw = match.group(1).strip()
        d = digits(raw)
        line_start = text.rfind("\n", 0, match.start()) + 1
        window = text[max(line_start, match.start() - _CUE_WINDOW) : match.start()]
        quote = _sentence_around(text, match.start(), match.end())
        if 7 <= len(d) <= 11 and _ROUTING_CUE.search(window):
            kind = ContactKind.ROUTING
        elif 6 <= len(d) <= 17 and _ACCOUNT_CUE.search(window):
            kind = ContactKind.ACCOUNT
        else:
            continue
        items.append(
            ExtractedItem(
                kind=kind, value=raw, quote=quote, purpose=Purpose.WIRE, origin=Origin.PATTERN
            )
        )
    return items


def find_all(text: str) -> list[ExtractedItem]:
    bank = find_bank_numbers(text)
    bank_digits = {digits(i.value) for i in bank}
    phones = [p for p in find_phones(text) if digits(p.value) not in bank_digits]
    return phones + bank
