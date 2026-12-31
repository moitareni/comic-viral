"""Async HTTP client (httpx + HTTP/2) with pooling, circuit breaker, retry+jitter, and Range resume."""
from __future__ import annotations

import asyncio
import random
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from ..config import (
    CIRCUIT_COOLDOWN_S,
    CIRCUIT_FAILURE_THRESHOLD,
    DEFAULT_HOST_DELAYS,
    HTTP_RETRIES,
    HTTP_TIMEOUT,
    USER_AGENT,
)
from ..domain.errors import DownloadError, SourceUnavailableError
from ..domain.textutils import sanitize_filename

try:
    import h2  # noqa: F401
    _HAS_H2 = True
except ImportError:
    _HAS_H2 = False


class HostCircuitBreaker:
    """Lightweight per-host circuit breaker to avoid cascading timeouts."""

    def __init__(
        self,
        failure_threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        cooldown_s: float = CIRCUIT_COOLDOWN_S,
    ):
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}

    def allow_request(self, host: str) -> bool:
        opened = self._opened_at.get(host)
        if opened is None:
            return True
        if (time.monotonic() - opened) >= self.cooldown_s:
            # Half-open: allow one recovery attempt
            self._opened_at.pop(host, None)
            self._failures[host] = max(0, self.failure_threshold - 1)
            return True
        return False

    def remaining_cooldown(self, host: str) -> float:
        opened = self._opened_at.get(host)
        if opened is None:
            return 0.0
        return max(0.0, self.cooldown_s - (time.monotonic() - opened))

    def record_success(self, host: str) -> None:
        self._failures.pop(host, None)
        self._opened_at.pop(host, None)

    def record_failure(self, host: str) -> None:
        count = self._failures.get(host, 0) + 1
        self._failures[host] = count
        if count >= self.failure_threshold:
            self._opened_at[host] = time.monotonic()

    def is_open(self, host: str) -> bool:
        return not self.allow_request(host)


class _HostRateLimiter:
    """Caps concurrency and enforces minimum delay between requests per host."""

    def __init__(
        self,
        max_per_host: int = 8,
        host_delays: dict[str, float] | None = None,
    ):
        self.max_per_host = max_per_host
        self.host_delays = host_delays or {}
        self._sems: dict[str, asyncio.Semaphore] = {}
        self._last_hit: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _delay_for(self, host: str) -> float:
        h = host.lower()
        for suffix, delay in self.host_delays.items():
            if h == suffix or h.endswith("." + suffix):
                return delay
        return 0.0

    def semaphore(self, host: str) -> asyncio.Semaphore:
        sem = self._sems.get(host)
        if sem is None:
            sem = asyncio.Semaphore(self.max_per_host)
            self._sems[host] = sem
        return sem

    async def wait_turn(self, host: str) -> None:
        delay = self._delay_for(host)
        if delay <= 0:
            return
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            prev = self._last_hit.get(host, 0.0)
            wait = delay - (now - prev)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_hit[host] = time.monotonic()


def _backoff_delay(response: httpx.Response | None, attempt: int) -> float:
    if response is not None:
        raw = response.headers.get("Retry-After")
        if raw:
            try:
                return min(float(raw), 10.0)
            except ValueError:
                pass
    base = min(0.6 * (2 ** (attempt - 1)), 8.0)
    return base + random.uniform(0.05, 0.35)


class AsyncHttpClient:
    """Shared async HTTP client with connection pooling, HTTP/2, and resilience."""

    def __init__(
        self,
        user_agent: str = USER_AGENT,
        timeout: float = HTTP_TIMEOUT,
        retries: int = HTTP_RETRIES,
        *,
        http2: bool = _HAS_H2,
        max_connections: int = 32,
        max_keepalive_connections: int = 16,
        max_per_host: int = 8,
        host_delays: dict[str, float] | None = None,
        circuit_breaker: HostCircuitBreaker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.user_agent = user_agent
        self.timeout = timeout
        self.retries = retries
        self.http2 = http2 and _HAS_H2
        self.breaker = circuit_breaker or HostCircuitBreaker()
        self._limiter = _HostRateLimiter(
            max_per_host=max_per_host,
            host_delays=DEFAULT_HOST_DELAYS if host_delays is None else host_delays,
        )
        self._client = httpx.AsyncClient(
            http2=self.http2,
            follow_redirects=True,
            timeout=httpx.Timeout(timeout),
            limits=httpx.Limits(
                max_connections=max_connections,
                max_keepalive_connections=max_keepalive_connections,
            ),
            headers={"User-Agent": user_agent},
            transport=transport,
        )

    async def __aenter__(self) -> "AsyncHttpClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    def _host(self, url: str) -> str:
        return urllib.parse.urlparse(url).netloc.lower()

    def _check_circuit(self, host: str) -> None:
        if not self.breaker.allow_request(host):
            rem = self.breaker.remaining_cooldown(host)
            raise SourceUnavailableError(
                f"Circuit open for {host} (retry in {rem:.0f}s)."
            )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        host = self._host(url)
        self._check_circuit(host)

        last_error: Exception | None = None
        async with self._limiter.semaphore(host):
            for attempt in range(1, self.retries + 1):
                self._check_circuit(host)
                await self._limiter.wait_turn(host)
                try:
                    resp = await self._client.request(
                        method, url, headers=headers, json=json_body
                    )
                except httpx.HTTPError as exc:
                    last_error = exc
                    self.breaker.record_failure(host)
                    if attempt < self.retries:
                        await asyncio.sleep(_backoff_delay(None, attempt))
                        continue
                    raise SourceUnavailableError(
                        f"{host} did not respond after {self.retries} attempts: {exc}"
                    ) from exc

                if resp.status_code == 429 or resp.status_code >= 500:
                    self.breaker.record_failure(host)
                    if attempt < self.retries:
                        await asyncio.sleep(_backoff_delay(resp, attempt))
                        continue
                    raise SourceUnavailableError(
                        f"{host} unavailable (HTTP {resp.status_code}) after "
                        f"{self.retries} attempts"
                    )

                if resp.status_code >= 400:
                    # 4xx errors (except 429) do not trip the circuit breaker
                    raise SourceUnavailableError(f"HTTP {resp.status_code} on {host}")

                self.breaker.record_success(host)
                return resp

        raise SourceUnavailableError(
            f"{host} did not respond after {self.retries} attempts: {last_error}"
        )

    # -- Simple requests -----------------------------------------------------

    async def get_bytes(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        resp = await self._request("GET", url, headers=headers)
        return resp.content

    async def get_text(self, url: str, headers: dict[str, str] | None = None) -> str:
        resp = await self._request("GET", url, headers=headers)
        return resp.text

    async def get_json(self, url: str, headers: dict[str, str] | None = None) -> Any:
        resp = await self._request("GET", url, headers=headers)
        try:
            return resp.json()
        except ValueError as exc:
            raise SourceUnavailableError(
                f"invalid JSON response from {self._host(url)}"
            ) from exc

    async def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> Any:
        merged = {"Content-Type": "application/json", **(headers or {})}
        resp = await self._request("POST", url, headers=merged, json_body=payload)
        try:
            return resp.json()
        except ValueError as exc:
            raise SourceUnavailableError(
                f"invalid JSON response from {self._host(url)}"
            ) from exc

    async def resolve_redirect(
        self, url: str, headers: dict[str, str] | None = None
    ) -> str:
        """Resolve redirects without downloading the full body (HEAD -> GET stream fallback)."""
        host = self._host(url)
        self._check_circuit(host)
        async with self._limiter.semaphore(host):
            await self._limiter.wait_turn(host)
            try:
                resp = await self._client.head(url, headers=headers)
                if resp.status_code < 400:
                    self.breaker.record_success(host)
                    return str(resp.url)
            except httpx.HTTPError:
                pass
            try:
                async with self._client.stream("GET", url, headers=headers) as resp:
                    if resp.status_code >= 400:
                        raise SourceUnavailableError(
                            f"HTTP {resp.status_code} on {host}"
                        )
                    self.breaker.record_success(host)
                    return str(resp.url)
            except httpx.HTTPError as exc:
                self.breaker.record_failure(host)
                raise SourceUnavailableError(
                    f"Failed to resolve {url}: {exc}"
                ) from exc

    # -- Streaming download with HTTP Range resume ---------------------------

    async def download_to_file(
        self,
        url: str,
        dest: Path,
        headers: dict[str, str] | None = None,
    ) -> str:
        """Download `url` to `dest` via a `.part` file with HTTP Range (206) resume."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        host = self._host(url)
        last_error: Exception | None = None

        async with self._limiter.semaphore(host):
            for attempt in range(1, self.retries + 1):
                self._check_circuit(host)
                await self._limiter.wait_turn(host)
                req_headers = dict(headers or {})
                existing_size = tmp.stat().st_size if tmp.exists() else 0
                if existing_size > 0:
                    req_headers["Range"] = f"bytes={existing_size}-"

                try:
                    async with self._client.stream(
                        "GET", url, headers=req_headers
                    ) as resp:
                        if resp.status_code == 416:
                            # Stale or oversized .part file -> restart cleanly
                            tmp.unlink(missing_ok=True)
                            if attempt < self.retries:
                                continue
                            raise DownloadError(f"HTTP 416 on {url}")

                        if resp.status_code == 429 or resp.status_code >= 500:
                            self.breaker.record_failure(host)
                            if attempt < self.retries:
                                await asyncio.sleep(_backoff_delay(resp, attempt))
                                continue
                            raise SourceUnavailableError(
                                f"HTTP {resp.status_code} on {host}"
                            )

                        if resp.status_code >= 400:
                            raise SourceUnavailableError(
                                f"HTTP {resp.status_code} on {host}"
                            )

                        mode = (
                            "ab"
                            if (resp.status_code == 206 and existing_size > 0)
                            else "wb"
                        )
                        with tmp.open(mode) as out:
                            async for chunk in resp.aiter_bytes(chunk_size=1024 * 1024):
                                if chunk:
                                    out.write(chunk)
                        final_url = str(resp.url)

                    tmp.replace(dest)
                    self.breaker.record_success(host)
                    return final_url
                except (DownloadError, SourceUnavailableError):
                    raise
                except (httpx.HTTPError, OSError) as exc:
                    last_error = exc
                    self.breaker.record_failure(host)
                    if attempt < self.retries:
                        await asyncio.sleep(_backoff_delay(None, attempt))
                        continue

        raise DownloadError(
            f"Failed after {self.retries} attempts ({last_error}): {url}"
        )

    async def download_with_resolved_name(
        self,
        url: str,
        output_root: Path,
        headers: dict[str, str] | None = None,
        fallback_name: str = "comic.cbz",
    ) -> tuple[Path, str, bool]:
        """Resolve redirects to detect filename and download with Range resume."""
        final_url = await self.resolve_redirect(url, headers=headers)
        raw_name = Path(urllib.parse.urlparse(final_url).path).name
        filename = sanitize_filename(
            urllib.parse.unquote_plus(raw_name), fallback=fallback_name
        )
        stem = Path(filename).stem or "comic"
        folder = output_root / stem
        dest = folder / filename
        if dest.exists() and dest.stat().st_size > 0:
            return dest, final_url, True
        resolved_after = await self.download_to_file(final_url, dest, headers=headers)
        return dest, resolved_after, False
