"""Request bodies for the HTTP API (responses are the analysis view JSON)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field, field_validator

from firstseen.core.models import AnchorContact, ContactKind


class CreateFile(BaseModel):
    file_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    property_address: str = Field(min_length=1, max_length=200)
    officer: str = Field(min_length=3, max_length=200)
    internal_domains: list[str] = Field(min_length=1, max_length=10)
    known_domains: list[str] = Field(default_factory=list, max_length=50)
    anchors: list[AnchorContact] = Field(min_length=1, max_length=100)
    opened_at: datetime | None = None

    @field_validator("internal_domains", "known_domains")
    @classmethod
    def lower(cls, value: list[str]) -> list[str]:
        return [v.strip().lower() for v in value if v.strip()]


class PastedThread(BaseModel):
    text: str = Field(min_length=10, max_length=500_000)


class RecordVerification(BaseModel):
    kind: ContactKind
    value: str = Field(min_length=3, max_length=64)
    verified_via: str = Field(min_length=7, max_length=32)
    method: str = Field(default="Called the number on file", max_length=200)
    by: str = Field(min_length=3, max_length=200)
    note: str = Field(default="", max_length=500)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ResolveReview(BaseModel):
    key: str = Field(min_length=3, max_length=120)
    payment_contact: bool
    by: str = Field(min_length=3, max_length=200)
    note: str = Field(default="", max_length=500)


class ReleaseRequest(BaseModel):
    by: str = Field(min_length=3, max_length=200)
