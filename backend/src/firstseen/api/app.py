"""FastAPI application: thin routes over the service. Run: uvicorn firstseen.api.app:app"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from firstseen import __version__
from firstseen.adapters.packet import render_packet
from firstseen.adapters.store import DbCache, Store
from firstseen.api.schemas import (
    CreateFile,
    PastedThread,
    RecordVerification,
    ReleaseRequest,
    ResolveReview,
)
from firstseen.api.service import ConflictError, NotFoundError, Service, split_upload
from firstseen.bootstrap import build_deps
from firstseen.config import Settings, get_settings
from firstseen.core.ingest import IngestError
from firstseen.core.models import ClosingFile, Verification

request_id: ContextVar[str] = ContextVar("request_id", default="-")
EVAL_RESULTS = Path(__file__).resolve().parents[1] / "demo" / "data" / "eval_results.json"
DEMO_CACHE = Path(__file__).resolve().parents[1] / "demo" / "data" / "model_cache.jsonl"


class JsonFormatter(logging.Formatter):
    _SKIP = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message"}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id.get(),
        }
        payload.update({k: v for k, v in record.__dict__.items() if k not in self._SKIP})
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    log = logging.getLogger("firstseen.api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = Store(settings.database_url)
        cache = DbCache(store)
        loaded = cache.load_jsonl(DEMO_CACHE)
        service = Service(store, build_deps(settings, cache))
        app.state.service = service
        app.state.settings = settings
        workers = [
            asyncio.create_task(service.worker())
            for _ in range(max(1, settings.worker_concurrency))
        ]
        if settings.seed_demo:
            from firstseen.demo.seed import seed_demo

            seeded = await seed_demo(service)
            log.info("demo seeded", extra={"files": seeded, "cache_rows": loaded})
        requeued = service.requeue_pending()
        log.info("api ready", extra={"live_models": settings.live_models, "requeued": requeued})
        try:
            yield
        finally:
            for task in workers:
                task.cancel()

    app = FastAPI(title="FirstSeen API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def with_request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id.reset(token)
        response.headers["X-Request-ID"] = rid
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "request_id_": rid,
                "ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return response

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(IngestError)
    async def bad_mail(_: Request, exc: IngestError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": f"Could not read mail: {exc}"})

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc), **exc.detail})

    def svc(request: Request) -> Service:
        service: Service = request.app.state.service
        return service

    @app.get("/health")
    async def health(request: Request) -> dict[str, Any]:
        service = svc(request)
        return {
            "status": "ok",
            "version": __version__,
            "db": service.store.ping(),
            "models": "live" if settings.live_models else "replay",
            "queue_depth": service.queue.qsize(),
        }

    @app.get("/api/files")
    async def list_files(request: Request) -> list[dict[str, Any]]:
        out = []
        for data, status, demo in svc(request).store.list_files():
            out.append(
                {
                    "file_id": data["file_id"],
                    "property_address": data["property_address"],
                    "opened_at": data["opened_at"],
                    "officer": data["officer"],
                    "status": status,
                    "demo": demo,
                    "anchors": len(data["anchors"]),
                }
            )
        return out

    @app.post("/api/files", status_code=201)
    async def create_file(request: Request, body: CreateFile) -> dict[str, str]:
        service = svc(request)
        if service.store.get_file(body.file_id) is not None:
            raise HTTPException(409, f"file {body.file_id} already exists")
        file = ClosingFile(
            file_id=body.file_id,
            property_address=body.property_address,
            opened_at=body.opened_at or datetime.now(UTC),
            officer=body.officer,
            internal_domains=tuple(body.internal_domains),
            known_domains=tuple(body.known_domains),
            anchors=tuple(body.anchors),
        )
        service.create_file(file)
        return {"file_id": file.file_id}

    @app.get("/api/files/{file_id}")
    async def get_file(request: Request, file_id: str) -> dict[str, Any]:
        service = svc(request)
        file = service.load_file(file_id)
        view = service.store.get_analysis(file_id)
        return {"file": file.model_dump(mode="json"), "analysis": view}

    @app.post("/api/files/{file_id}/messages", status_code=202)
    async def upload_messages(
        request: Request, file_id: str, files: Annotated[list[UploadFile], File()]
    ) -> dict[str, Any]:
        service = svc(request)
        limit = settings.max_upload_mb * 1024 * 1024
        raws: list[bytes] = []
        for upload in files:
            data = await upload.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, f"{upload.filename} is over {settings.max_upload_mb} MB")
            raws.extend(split_upload(upload.filename or "", data))
        if not raws:
            raise HTTPException(422, "no messages in upload")
        added, duplicates = service.add_raw(file_id, raws)
        job_id = service.enqueue(file_id)
        return {"job_id": job_id, "added": added, "duplicates": duplicates}

    @app.post("/api/files/{file_id}/pasted", status_code=202)
    async def paste_thread(request: Request, file_id: str, body: PastedThread) -> dict[str, Any]:
        service = svc(request)
        added, duplicates = service.add_pasted(file_id, body.text)
        return {"job_id": service.enqueue(file_id), "added": added, "duplicates": duplicates}

    @app.post("/api/files/{file_id}/analyse", status_code=202)
    async def reanalyse(request: Request, file_id: str) -> dict[str, str]:
        service = svc(request)
        service.load_file(file_id)
        return {"job_id": service.enqueue(file_id)}

    @app.get("/api/jobs/{job_id}")
    async def job(request: Request, job_id: str) -> dict[str, Any]:
        found = svc(request).store.get_job(job_id)
        if found is None:
            raise HTTPException(404, "no such job")
        return found

    @app.post("/api/files/{file_id}/verifications", status_code=202)
    async def verify(request: Request, file_id: str, body: RecordVerification) -> dict[str, str]:
        try:
            job_id = svc(request).record_verification(file_id, Verification(**body.model_dump()))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"job_id": job_id}

    @app.post("/api/files/{file_id}/reviews", status_code=202)
    async def resolve(request: Request, file_id: str, body: ResolveReview) -> dict[str, str]:
        job_id = svc(request).resolve_review(
            file_id, body.key, body.payment_contact, body.by, body.note
        )
        return {"job_id": job_id}

    @app.post("/api/files/{file_id}/release")
    async def release(request: Request, file_id: str, body: ReleaseRequest) -> dict[str, Any]:
        return svc(request).attempt_release(file_id, body.by)

    @app.get("/api/review-queue")
    async def review_queue(request: Request) -> list[dict[str, Any]]:
        return svc(request).review_queue()

    @app.get("/api/files/{file_id}/audit.json")
    async def audit(request: Request, file_id: str) -> dict[str, Any]:
        service = svc(request)
        view = service.store.get_analysis(file_id)
        if view is None:
            raise HTTPException(404, "not analysed yet")
        return {
            "file_id": file_id,
            "ledger": view["ledger"],
            "verdict": view["verdict"],
            "audit_log": service.store.audit_log(file_id),
        }

    @app.get("/api/files/{file_id}/packet.pdf")
    async def packet(request: Request, file_id: str) -> Response:
        service = svc(request)
        view = service.store.get_analysis(file_id)
        if view is None:
            raise HTTPException(404, "not analysed yet")
        pdf = render_packet(view, service.store.audit_log(file_id))
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="firstseen-{file_id}.pdf"'},
        )

    @app.get("/api/eval")
    async def eval_results() -> dict[str, Any]:
        if not EVAL_RESULTS.exists():
            raise HTTPException(404, "evaluation results are not bundled in this build")
        data: dict[str, Any] = json.loads(EVAL_RESULTS.read_text())
        return data

    return app


app = create_app()
