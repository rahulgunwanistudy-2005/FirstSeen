"""Domain types. Pure data: no I/O, no framework imports beyond Pydantic."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ContactKind(StrEnum):
    PHONE = "phone"
    ACCOUNT = "account_number"
    ROUTING = "routing_number"
    BANK_NAME = "bank_name"
    BENEFICIARY = "beneficiary_name"
    INSTRUCTION = "payment_instruction"


IDENTITY_KINDS: frozenset[ContactKind] = frozenset(
    {ContactKind.PHONE, ContactKind.ACCOUNT, ContactKind.ROUTING, ContactKind.BENEFICIARY}
)
"""Kinds that identify where money or a verification call goes. These enter the ledger."""


class Purpose(StrEnum):
    CALLBACK = "callback_verification"
    WIRE = "wire_payment"
    SIGNATURE = "signature_block"
    GENERAL = "general_contact"
    NONE = "none"


class Party(StrEnum):
    BUYER = "buyer"
    SELLER = "seller"
    TITLE_COMPANY = "title_company"
    LENDER = "lender"
    AGENT = "real_estate_agent"
    ATTORNEY = "attorney"
    BANK = "bank"
    UNKNOWN = "unknown"


class Origin(StrEnum):
    """Which reader found an extracted item."""

    MODEL = "model"
    PATTERN = "pattern"
    BOTH = "model+pattern"


class Channel(StrEnum):
    FILE_OPENING = "file_opening"
    EMAIL_BODY = "email_body"
    EMAIL_QUOTED = "email_quoted"
    ATTACHMENT_TEXT = "attachment_text"
    ATTACHMENT_SCAN = "attachment_scan"
    OUT_OF_BAND = "out_of_band"


class AuthVerdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    SOFTFAIL = "softfail"
    NONE = "none"
    UNKNOWN = "unknown"


class AuthResults(Frozen):
    spf: AuthVerdict = AuthVerdict.UNKNOWN
    dkim: AuthVerdict = AuthVerdict.UNKNOWN
    dmarc: AuthVerdict = AuthVerdict.UNKNOWN
    dkim_domain: str | None = None


class Location(Frozen):
    message_id: str
    attachment: str | None = None
    page: int | None = None

    def label(self) -> str:
        if self.attachment is None:
            return "email body"
        return f"{self.attachment}, page {self.page}" if self.page else self.attachment


class Attachment(Frozen):
    filename: str
    content_type: str
    content_hash: str
    data: bytes = Field(repr=False)


class Message(Frozen):
    """One email in a thread, with quoted history separated from what it newly says."""

    message_id: str
    content_hash: str
    date: datetime
    sender_name: str
    sender_address: str
    reply_to: str | None
    to: tuple[str, ...]
    subject: str
    body: str
    new_text: str
    auth: AuthResults
    attachments: tuple[Attachment, ...] = ()

    @property
    def sender_domain(self) -> str:
        return self.sender_address.rsplit("@", 1)[-1].lower()


class Segment(Frozen):
    """A unit of text sent to extraction: a message's new text or one attachment page."""

    segment_id: str
    location: Location
    channel: Channel
    text: str
    content_hash: str


class ExtractedItem(Frozen):
    kind: ContactKind
    value: str
    quote: str
    purpose: Purpose = Purpose.NONE
    party: Party = Party.UNKNOWN
    party_name: str = ""
    origin: Origin = Origin.MODEL


class Mention(Frozen):
    """An extracted item placed in its message, with a normalised identity key."""

    key: str
    kind: ContactKind
    display: str
    item: ExtractedItem
    location: Location
    channel: Channel
    at: datetime
    introduced_by: str
    segment_id: str


class AnchorContact(Frozen):
    kind: ContactKind
    value: str
    party: Party
    party_name: str


class Verification(Frozen):
    """An out-of-band confirmation recorded by the officer, not inferred from email text."""

    kind: ContactKind
    value: str
    verified_via: str
    method: str
    by: str
    at: datetime
    note: str = ""


class ReviewResolution(Frozen):
    """An officer's answer to a review item: is this new number used for payment?"""

    key: str
    payment_contact: bool
    by: str
    at: datetime
    note: str = ""


class ClosingFile(Frozen):
    file_id: str
    property_address: str
    opened_at: datetime
    officer: str
    internal_domains: tuple[str, ...]
    known_domains: tuple[str, ...]
    anchors: tuple[AnchorContact, ...]
    verifications: tuple[Verification, ...] = ()
    review_resolutions: tuple[ReviewResolution, ...] = ()
    wire_amount_cents: int | None = None


class DecisionAnswer(Frozen):
    question: str
    probability: float
    confidence: float
    source: str


class MessageDecisions(Frozen):
    message_id: str
    answers: tuple[DecisionAnswer, ...]
    tokens: int = 0

    def get(self, question: str) -> DecisionAnswer | None:
        return next((a for a in self.answers if a.question == question), None)
