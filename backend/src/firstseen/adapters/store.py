"""Persistence: SQLAlchemy 2 over Postgres in production and SQLite locally."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class FileRow(Base):
    __tablename__ = "closing_files"
    file_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    demo: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MessageRow(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("file_id", "content_hash"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("closing_files.file_id", ondelete="CASCADE"))
    content_hash: Mapped[str] = mapped_column(String(64))
    raw: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class JobRow(Base):
    __tablename__ = "jobs"
    job_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("closing_files.file_id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AnalysisRow(Base):
    __tablename__ = "analyses"
    file_id: Mapped[str] = mapped_column(
        ForeignKey("closing_files.file_id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16))
    view: Mapped[dict[str, Any]] = mapped_column(JSON)
    ledger_head: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LedgerEventRow(Base):
    __tablename__ = "ledger_events"
    __table_args__ = (UniqueConstraint("file_id", "seq"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("closing_files.file_id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    hash: Mapped[str] = mapped_column(String(64))
    body: Mapped[dict[str, Any]] = mapped_column(JSON)


class AuditRow(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)


class CacheRow(Base):
    __tablename__ = "model_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Store:
    def __init__(self, url: str) -> None:
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgres://")
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
        args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(url, connect_args=args, pool_pre_ping=True)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self._sessions() as s, s.begin():
            yield s

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(text("select 1"))
        return True

    # files
    def upsert_file(self, file_id: str, data: dict[str, Any], demo: bool = False) -> None:
        with self.session() as s:
            row = s.get(FileRow, file_id)
            if row is None:
                s.add(FileRow(file_id=file_id, data=data, demo=demo))
            else:
                row.data = data

    def get_file(self, file_id: str) -> dict[str, Any] | None:
        with self.session() as s:
            row = s.get(FileRow, file_id)
            return dict(row.data) if row else None

    def list_files(self) -> list[tuple[dict[str, Any], str | None, bool]]:
        with self.session() as s:
            rows = s.execute(
                select(FileRow, AnalysisRow.status)
                .outerjoin(AnalysisRow, AnalysisRow.file_id == FileRow.file_id)
                .order_by(FileRow.created_at)
            ).all()
            return [(dict(f.data), status, f.demo) for f, status in rows]

    def count_files(self) -> int:
        with self.session() as s:
            return len(s.execute(select(FileRow.file_id)).all())

    # messages
    def add_messages(self, file_id: str, raws: list[tuple[str, bytes]]) -> int:
        """Store raw messages; duplicates by content hash are ignored. Returns new count."""
        added = 0
        with self.session() as s:
            existing = set(
                s.scalars(select(MessageRow.content_hash).where(MessageRow.file_id == file_id))
            )
            for content_hash, raw in raws:
                if content_hash in existing:
                    continue
                existing.add(content_hash)
                s.add(MessageRow(file_id=file_id, content_hash=content_hash, raw=raw))
                added += 1
        return added

    def raw_messages(self, file_id: str) -> list[bytes]:
        with self.session() as s:
            return list(
                s.scalars(
                    select(MessageRow.raw)
                    .where(MessageRow.file_id == file_id)
                    .order_by(MessageRow.id)
                )
            )

    # jobs
    def create_job(self, file_id: str) -> str:
        job_id = str(uuid.uuid4())
        with self.session() as s:
            s.add(JobRow(job_id=job_id, file_id=file_id))
        return job_id

    def update_job(self, job_id: str, **fields: Any) -> None:
        with self.session() as s:
            row = s.get(JobRow, job_id)
            if row is not None:
                for key, value in fields.items():
                    setattr(row, key, value)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.session() as s:
            row = s.get(JobRow, job_id)
            if row is None:
                return None
            return {
                "job_id": row.job_id,
                "file_id": row.file_id,
                "status": row.status,
                "error": row.error,
                "attempts": row.attempts,
                "created_at": row.created_at,
                "started_at": row.started_at,
                "finished_at": row.finished_at,
            }

    def pending_jobs(self) -> list[tuple[str, str]]:
        with self.session() as s:
            rows = s.execute(
                select(JobRow.job_id, JobRow.file_id)
                .where(JobRow.status.in_(["queued", "running"]))
                .order_by(JobRow.created_at)
            ).all()
            return [(r[0], r[1]) for r in rows]

    # analyses and ledger
    def save_analysis(
        self,
        file_id: str,
        status: str,
        view: dict[str, Any],
        head: str,
        events: list[dict[str, Any]],
    ) -> None:
        with self.session() as s:
            row = s.get(AnalysisRow, file_id)
            if row is None:
                s.add(AnalysisRow(file_id=file_id, status=status, view=view, ledger_head=head))
            else:
                row.status, row.view, row.ledger_head, row.updated_at = status, view, head, now()
            s.query(LedgerEventRow).filter(LedgerEventRow.file_id == file_id).delete()
            for event in events:
                s.add(
                    LedgerEventRow(
                        file_id=file_id, seq=int(event["seq"]), hash=str(event["hash"]), body=event
                    )
                )

    def get_analysis(self, file_id: str) -> dict[str, Any] | None:
        with self.session() as s:
            row = s.get(AnalysisRow, file_id)
            return dict(row.view) if row else None

    def stored_chain(self, file_id: str) -> list[dict[str, Any]]:
        with self.session() as s:
            return [
                dict(r.body)
                for r in s.scalars(
                    select(LedgerEventRow)
                    .where(LedgerEventRow.file_id == file_id)
                    .order_by(LedgerEventRow.seq)
                )
            ]

    def all_analyses(self) -> list[dict[str, Any]]:
        with self.session() as s:
            return [dict(r.view) for r in s.scalars(select(AnalysisRow))]

    # audit
    def audit(self, file_id: str, actor: str, action: str, detail: dict[str, Any]) -> None:
        with self.session() as s:
            s.add(
                AuditRow(
                    file_id=file_id,
                    actor=actor,
                    action=action,
                    detail=json.loads(json.dumps(detail, default=str)),
                )
            )

    def audit_log(self, file_id: str) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(
                select(AuditRow).where(AuditRow.file_id == file_id).order_by(AuditRow.id)
            )
            return [
                {"at": r.at.isoformat(), "actor": r.actor, "action": r.action, "detail": r.detail}
                for r in rows
            ]


class DbCache:
    """Model-result cache in the database, shared by every API instance."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def get(self, key: str) -> str | None:
        with self._store.session() as s:
            row = s.get(CacheRow, key)
            return row.value if row else None

    def put(self, key: str, value: str) -> None:
        with self._store.session() as s:
            row = s.get(CacheRow, key)
            if row is None:
                s.add(CacheRow(key=key, value=value))
            else:
                row.value = value

    def load_jsonl(self, path: Path) -> int:
        if not path.exists():
            return 0
        count = 0
        with self._store.session() as s:
            for line in path.read_text().splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                if s.get(CacheRow, row["key"]) is None:
                    s.add(CacheRow(key=row["key"], value=row["value"]))
                    count += 1
        return count
