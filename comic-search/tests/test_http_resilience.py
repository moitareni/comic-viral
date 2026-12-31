"""Offline HTTP resilience tests with respx: retry, circuit breaker, and Range resume."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
import respx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comic_search.domain.errors import SourceUnavailableError
from comic_search.infrastructure.http import AsyncHttpClient, HostCircuitBreaker


@pytest.mark.asyncio
@respx.mock
async def test_retry_succeeds_after_503_and_429() -> None:
    route = respx.get("https://example.test/api").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    async with AsyncHttpClient(retries=3, host_delays={}, http2=False) as http:
        data = await http.get_json("https://example.test/api")
    assert data == {"ok": True}
    assert route.call_count == 3


@pytest.mark.asyncio
@respx.mock
async def test_circuit_breaker_opens_and_fast_fails() -> None:
    route = respx.get("https://down.test/data").mock(return_value=httpx.Response(504))
    breaker = HostCircuitBreaker(failure_threshold=2, cooldown_s=60.0)
    async with AsyncHttpClient(
        retries=2, host_delays={}, circuit_breaker=breaker, http2=False
    ) as http:
        with pytest.raises(SourceUnavailableError):
            await http.get_text("https://down.test/data")
        assert breaker.is_open("down.test") is True
        calls_before = route.call_count

        # Second call must fail fast without hitting the network
        with pytest.raises(SourceUnavailableError, match="Circuit open"):
            await http.get_text("https://down.test/data")
        assert route.call_count == calls_before


@pytest.mark.asyncio
@respx.mock
async def test_download_range_resume_appends_to_part(tmp_path: Path) -> None:
    dest = tmp_path / "issue.cbz"
    part = dest.with_suffix(".cbz.part")
    part.write_bytes(b"HELLO_")

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Range") == "bytes=6-"
        return httpx.Response(206, content=b"WORLD!")

    respx.get("https://files.test/issue.cbz").mock(side_effect=_handler)
    async with AsyncHttpClient(retries=2, host_delays={}, http2=False) as http:
        await http.download_to_file("https://files.test/issue.cbz", dest)

    assert dest.is_file()
    assert not part.exists()
    assert dest.read_bytes() == b"HELLO_WORLD!"
