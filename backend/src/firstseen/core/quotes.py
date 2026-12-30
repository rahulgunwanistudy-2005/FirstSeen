"""Verbatim quote checks: an extracted item is kept only if its quote is in the source."""

from __future__ import annotations

import unicodedata

from firstseen.core.models import ContactKind, ExtractedItem
from firstseen.core.normalize import digits

_NUMERIC_KINDS = frozenset({ContactKind.PHONE, ContactKind.ACCOUNT, ContactKind.ROUTING})


def _squash(text: str) -> str:
    """Compare text the way a reader would: same characters, any run of whitespace equal."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    return " ".join(text.split())


def quote_in_source(quote: str, source: str) -> bool:
    q = _squash(quote)
    return bool(q) and q in _squash(source)


def value_in_quote(item: ExtractedItem) -> bool:
    if item.kind in _NUMERIC_KINDS:
        value_digits = digits(item.value)
        return bool(value_digits) and value_digits in digits(item.quote)
    return _squash(item.value).casefold() in _squash(item.quote).casefold()


def grounded(item: ExtractedItem, source: str) -> bool:
    """True when the quote is verbatim in the source and the value is inside the quote."""
    return quote_in_source(item.quote, source) and value_in_quote(item)
