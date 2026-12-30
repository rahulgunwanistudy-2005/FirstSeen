"""Deterministic header forensics. Signals only: the ledger, not these, decides a hold."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from firstseen.core.models import AuthVerdict, ClosingFile, Message

# A small skeleton map for the confusables that matter in domains (Unicode TR39 subset).
_CONFUSABLE = str.maketrans(
    {
        "0": "o",
        "1": "l",
        "3": "e",
        "5": "s",
        "|": "l",
        "!": "l",
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ԁ": "d",
        "ɡ": "g",
        "ո": "n",
        "ս": "u",
        "ⅼ": "l",
        "ı": "i",
    }
)
LOOKALIKE_MAX_DISTANCE = 2


class Signal(StrEnum):
    SPF_FAIL = "spf_fail"
    DKIM_FAIL = "dkim_fail"
    DMARC_FAIL = "dmarc_fail"
    REPLY_TO_MISMATCH = "reply_to_mismatch"
    LOOKALIKE_DOMAIN = "lookalike_domain"
    NEW_SENDING_DOMAIN = "new_sending_domain"
    NON_ASCII_DOMAIN = "non_ascii_domain"


@dataclass(frozen=True, slots=True)
class HeaderFinding:
    signal: Signal
    message_id: str
    detail: str


def skeleton(domain: str) -> str:
    text = unicodedata.normalize("NFKC", domain.casefold())
    text = text.translate(_CONFUSABLE).replace("rn", "m").replace("vv", "w")
    return text


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def lookalike_of(domain: str, trusted: set[str]) -> str | None:
    """The trusted domain this one imitates, if it is close but not equal."""
    d = domain.casefold()
    if d in trusted:
        return None
    for good in sorted(trusted):
        if skeleton(d) == skeleton(good):
            return good
        label, good_label = d.split(".")[0], good.split(".")[0]
        if edit_distance(label, good_label) <= LOOKALIKE_MAX_DISTANCE and len(good_label) >= 5:
            return good
    return None


def _domain(address: str) -> str:
    return address.rsplit("@", 1)[-1].casefold()


def inspect_thread(file: ClosingFile, messages: list[Message]) -> list[HeaderFinding]:
    trusted = {d.casefold() for d in (*file.internal_domains, *file.known_domains)}
    seen_domains = set(trusted)
    findings: list[HeaderFinding] = []
    for m in messages:
        domain = m.sender_domain
        auth = m.auth
        for verdict, signal, label in (
            (auth.spf, Signal.SPF_FAIL, "SPF"),
            (auth.dkim, Signal.DKIM_FAIL, "DKIM"),
            (auth.dmarc, Signal.DMARC_FAIL, "DMARC"),
        ):
            if verdict in {AuthVerdict.FAIL, AuthVerdict.SOFTFAIL}:
                findings.append(HeaderFinding(signal, m.message_id, f"{label} {verdict.value}"))
        if m.reply_to and _domain(m.reply_to) != domain:
            findings.append(
                HeaderFinding(
                    Signal.REPLY_TO_MISMATCH,
                    m.message_id,
                    f"Replies go to {m.reply_to}, not the sender {m.sender_address}",
                )
            )
        if not domain.isascii():
            findings.append(HeaderFinding(Signal.NON_ASCII_DOMAIN, m.message_id, domain))
        imitated = lookalike_of(domain, trusted)
        if imitated:
            findings.append(
                HeaderFinding(
                    Signal.LOOKALIKE_DOMAIN, m.message_id, f"{domain} imitates {imitated}"
                )
            )
        if domain not in seen_domains:
            findings.append(
                HeaderFinding(
                    Signal.NEW_SENDING_DOMAIN,
                    m.message_id,
                    f"First message from {domain} in this file",
                )
            )
            seen_domains.add(domain)
    return findings
