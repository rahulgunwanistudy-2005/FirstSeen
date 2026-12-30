"""Deterministic identity keys for payment contacts.

Two spellings of one number must share a key; a one-digit change must not.
"""

from __future__ import annotations

import re
import unicodedata

import phonenumbers

from firstseen.core.models import ContactKind

DEFAULT_REGION = "US"
INVALID_ROUTING_PREFIX = "routing-invalid:"
_ABA_WEIGHTS = (3, 7, 1, 3, 7, 1, 3, 7, 1)
_NAME_NOISE = re.compile(
    r"\b(llc|inc|incorporated|ltd|co|corp|corporation|company|na|n\.a\.|the|trust|bank)\b"
)


def digits(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", text) if ch.isdigit())


def aba_checksum_ok(routing: str) -> bool:
    d = digits(routing)
    if len(d) != 9:
        return False
    return sum(int(c) * w for c, w in zip(d, _ABA_WEIGHTS, strict=True)) % 10 == 0


def phone_key(raw: str, region: str = DEFAULT_REGION) -> str | None:
    """E.164 for a possible phone number, ignoring extensions; None if not a phone."""
    try:
        parsed = phonenumbers.parse(unicodedata.normalize("NFKC", raw), region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_possible_number(parsed):
        return None
    parsed.extension = None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def phone_display(key: str) -> str:
    parsed = phonenumbers.parse(key, None)
    if parsed.country_code == 1:
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL)


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKC", name).casefold()
    text = _NAME_NOISE.sub(" ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(token for token in text.split() if len(token) > 1)


def mask_account(account_digits: str) -> str:
    if len(account_digits) <= 4:
        return "•" * len(account_digits)
    return f"••••{account_digits[-4:]}"


def identity(kind: ContactKind, raw: str) -> tuple[str, str] | None:
    """Return (key, display) for an identity contact, or None when the value is not one.

    Keys are namespaced by kind so a 10-digit account cannot collide with a phone.
    """
    match kind:
        case ContactKind.PHONE:
            key = phone_key(raw)
            return (f"phone:{key}", phone_display(key)) if key else None
        case ContactKind.ROUTING:
            d = digits(raw)
            if aba_checksum_ok(d):
                return (f"routing:{d}", d)
            # Kept, not dropped: a misread or altered routing number must stop the wire.
            return (f"{INVALID_ROUTING_PREFIX}{d}", f"{d} (fails ABA check)") if d else None
        case ContactKind.ACCOUNT:
            d = digits(raw)
            return (f"account:{d}", mask_account(d)) if 4 <= len(d) <= 17 else None
        case ContactKind.BENEFICIARY:
            n = normalize_name(raw)
            return (f"beneficiary:{n}", raw.strip()) if n else None
        case _:
            return None
