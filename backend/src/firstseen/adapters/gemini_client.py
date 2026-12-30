"""Shared Gemini plumbing: one client per key, timeouts, and retry with backoff."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any

from firstseen.application.ports import ModelUnavailableError

log = logging.getLogger(__name__)

RETRYABLE_CODES = frozenset({429, 500, 502, 503, 504})
DEFAULT_BACKOFF_S: tuple[float, ...] = (1.0, 3.0, 8.0)


class RateLimiter:
    """Spaces calls to stay under a requests-per-minute budget (free-tier quotas)."""

    def __init__(self, rpm: int | None) -> None:
        self._interval = 60.0 / rpm if rpm else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        if not self._interval:
            return
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self._interval
        if delay > 0:
            await asyncio.sleep(delay)


def make_client(api_key: str, *, api_version: str | None = None, timeout_ms: int = 30_000) -> Any:
    from google import genai
    from google.genai import types

    # The SDK's own retry is switched off so `with_retries` is the single retry policy.
    options = types.HttpOptions(
        timeout=timeout_ms,
        retry_options=types.HttpRetryOptions(attempts=1),
        api_version=api_version,
    )
    return genai.Client(api_key=api_key, http_options=options)


def _status(exc: BaseException) -> int | None:
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) else None


async def with_retries[T](
    call: Callable[[], Awaitable[T]],
    *,
    what: str,
    backoff_s: tuple[float, ...] = DEFAULT_BACKOFF_S,
    deadline_s: float = 45.0,
    limiter: RateLimiter | None = None,
) -> T:
    """Run `call`, retrying rate limits and server errors with jittered backoff.

    A 4xx other than 429 is not retried: a bad key or bad request will not change.
    """
    attempts = len(backoff_s) + 1
    for attempt in range(attempts):
        if limiter is not None:
            await limiter.wait()
        try:
            return await asyncio.wait_for(call(), timeout=deadline_s)
        except TimeoutError as exc:
            if attempt == attempts - 1:
                raise ModelUnavailableError(f"{what}: timed out") from exc
            status: int | None = 504
        except Exception as exc:  # the SDK raises several error families; we classify by code
            status = _status(exc)
            # No status means the request never got an HTTP answer (connection dropped,
            # DNS, TLS): transient by nature, so it is retried like a 503.
            # A daily quota will not refill within any backoff we can afford; fail fast so a
            # fallback model in the chain gets the call instead.
            daily_quota = status == 429 and "PerDay" in str(exc)
            retryable = (status is None or status in RETRYABLE_CODES) and not daily_quota
            if not retryable or attempt == attempts - 1:
                raise ModelUnavailableError(f"{what}: {type(exc).__name__} {status}") from exc
        pause = backoff_s[attempt] * (1 + random.random() * 0.25)
        log.warning("model call retry", extra={"what": what, "status": status, "pause": pause})
        await asyncio.sleep(pause)
    raise AssertionError("unreachable")  # pragma: no cover
