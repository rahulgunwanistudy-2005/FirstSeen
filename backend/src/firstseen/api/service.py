"""Use cases behind the HTTP routes: files, messages, analysis jobs, verifications, review."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from firstseen.adapters.store import Store, now
from firstseen.application.pipeline import Deps, analyze
from firstseen.application.views import analysis_view, history_check
from firstseen.core.ingest import IngestError, parse_eml, parse_pasted, thread_order
from firstseen.core.models import (
    ClosingFile,
    Message,
    ReviewResolution,
    Verification,
)
from firstseen.core.normalize import identity

log = logging.getLogger(__name__)


class NotFoundError(LookupError):
    pass


class ConflictError(RuntimeError):
    def __init__(self, message: str, detail: dict[str, Any]) -> None:
        super().__init__(message)
        self.detail = detail


def split_upload(filename: str, data: bytes) -> list[bytes]:
    """One upload may be a single .eml or an .mbox of many messages."""
    name = filename.lower()
    if name.endswith(".mbox") or data.startswith(b"From "):
        return _mbox_chunks(data)
    return [data]


def _mbox_chunks(data: bytes) -> list[bytes]:
    import re

    return [c for c in re.split(rb"(?m)^From [^\n]*\n", data) if c.strip()]


class Service:
    def __init__(self, store: Store, deps: Deps) -> None:
        self.store = store
        self.deps = deps
        self.queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._locks: dict[str, asyncio.Lock] = {}

    # files -------------------------------------------------------------------------
    def create_file(self, file: ClosingFile, demo: bool = False) -> None:
        self.store.upsert_file(file.file_id, file.model_dump(mode="json"), demo=demo)
        self.store.audit(file.file_id, file.officer, "file_opened", {"anchors": len(file.anchors)})

    def load_file(self, file_id: str) -> ClosingFile:
        data = self.store.get_file(file_id)
        if data is None:
            raise NotFoundError(f"no closing file {file_id}")
        return ClosingFile.model_validate(data)

    def messages(self, file_id: str) -> list[Message]:
        parsed = []
        for raw in self.store.raw_messages(file_id):
            try:
                parsed.append(parse_eml(raw))
            except IngestError as exc:
                log.warning(
                    "stored message unreadable", extra={"file_id": file_id, "error": str(exc)}
                )
        return thread_order(parsed)

    # ingest ------------------------------------------------------------------------
    def add_raw(self, file_id: str, raws: list[bytes]) -> tuple[int, int]:
        self.load_file(file_id)
        accepted: list[tuple[str, bytes]] = []
        for raw in raws:
            message = parse_eml(raw)
            accepted.append((message.content_hash, raw))
        added = self.store.add_messages(file_id, accepted)
        return added, len(accepted) - added

    def add_pasted(self, file_id: str, text: str) -> tuple[int, int]:
        messages = parse_pasted(text)
        raws = [self._reserialise(m) for m in messages]
        return self.add_raw(file_id, raws)

    @staticmethod
    def _reserialise(message: Message) -> bytes:
        from email.message import EmailMessage
        from email.utils import format_datetime

        msg = EmailMessage()
        msg["From"] = f"{message.sender_name} <{message.sender_address}>"
        msg["Subject"] = message.subject
        msg["Date"] = format_datetime(message.date)
        msg["Message-ID"] = message.message_id
        msg.set_content(message.body)
        return bytes(msg)

    # jobs --------------------------------------------------------------------------
    def enqueue(self, file_id: str) -> str:
        job_id = self.store.create_job(file_id)
        self.queue.put_nowait((job_id, file_id))
        return job_id

    def requeue_pending(self) -> int:
        pending = self.store.pending_jobs()
        for job_id, file_id in pending:
            self.queue.put_nowait((job_id, file_id))
        return len(pending)

    async def run_job(self, job_id: str, file_id: str) -> None:
        lock = self._locks.setdefault(file_id, asyncio.Lock())
        async with lock:
            job = self.store.get_job(job_id)
            attempts = (job["attempts"] if job else 0) + 1
            self.store.update_job(job_id, status="running", started_at=now(), attempts=attempts)
            try:
                await self.analyse_now(file_id)
            except Exception as exc:  # job boundary: record any failure, never crash the worker
                log.exception("analysis job failed", extra={"job_id": job_id})
                status = "queued" if attempts < 2 else "failed"
                self.store.update_job(job_id, status=status, error=f"{type(exc).__name__}: {exc}")
                if status == "queued":
                    await asyncio.sleep(2)
                    self.queue.put_nowait((job_id, file_id))
                return
            self.store.update_job(job_id, status="done", finished_at=now(), error=None)

    async def analyse_now(self, file_id: str) -> dict[str, Any]:
        file = self.load_file(file_id)
        analysis = await analyze(file, self.messages(file_id), self.deps)
        events = [e.model_dump(mode="json") for e in analysis.ledger.events]
        history = history_check(self.store.stored_chain(file_id), events)
        view = analysis_view(analysis, history)
        self.store.save_analysis(
            file_id, analysis.verdict.status.value, view, analysis.ledger.head_hash, events
        )
        self.store.audit(
            file_id,
            "firstseen",
            "analysed",
            {
                "status": analysis.verdict.status.value,
                "ledger_head": analysis.ledger.head_hash,
                "history": history,
            },
        )
        return view

    async def worker(self) -> None:
        while True:
            job_id, file_id = await self.queue.get()
            try:
                await self.run_job(job_id, file_id)
            finally:
                self.queue.task_done()

    # officer actions ---------------------------------------------------------------
    def record_verification(self, file_id: str, verification: Verification) -> str:
        file = self.load_file(file_id)
        if identity(verification.kind, verification.value) is None:
            raise ValueError("that value is not a valid contact of the given kind")
        updated = file.model_copy(update={"verifications": (*file.verifications, verification)})
        self.store.upsert_file(file_id, updated.model_dump(mode="json"))
        self.store.audit(
            file_id, verification.by, "verification_recorded", verification.model_dump(mode="json")
        )
        return self.enqueue(file_id)

    def resolve_review(
        self, file_id: str, key: str, payment_contact: bool, by: str, note: str
    ) -> str:
        file = self.load_file(file_id)
        view = self.store.get_analysis(file_id) or {}
        open_keys = {f["key"] for f in view.get("review_items", [])}
        if key not in open_keys:
            raise NotFoundError(f"{key} is not waiting for review in {file_id}")
        resolution = ReviewResolution(
            key=key, payment_contact=payment_contact, by=by, at=datetime.now(UTC), note=note
        )
        others = tuple(r for r in file.review_resolutions if r.key != key)
        updated = file.model_copy(update={"review_resolutions": (*others, resolution)})
        self.store.upsert_file(file_id, updated.model_dump(mode="json"))
        self.store.audit(file_id, by, "review_resolved", resolution.model_dump(mode="json"))
        return self.enqueue(file_id)

    def attempt_release(self, file_id: str, by: str) -> dict[str, Any]:
        view = self.store.get_analysis(file_id)
        if view is None:
            raise NotFoundError(f"{file_id} has not been analysed yet")
        verdict = view["verdict"]
        if verdict["status"] != "clear":
            self.store.audit(
                file_id,
                by,
                "release_blocked",
                {"status": verdict["status"], "headline": verdict["headline"]},
            )
            raise ConflictError(
                verdict["headline"], {"status": verdict["status"], "findings": verdict["findings"]}
            )
        self.store.audit(file_id, by, "release_approved", {"ledger_head": verdict["ledger_head"]})
        return {"released": True, "ledger_head": verdict["ledger_head"]}

    def review_queue(self) -> list[dict[str, Any]]:
        items = []
        for view in self.store.all_analyses():
            for finding in view.get("review_items", []):
                items.append(
                    {
                        "file_id": view["file"]["file_id"],
                        "property_address": view["file"]["property_address"],
                        **finding,
                    }
                )
        return sorted(items, key=lambda i: i.get("confidence") or 0.0)
