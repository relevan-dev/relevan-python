import httpx
import pytest

from relevan import _rate_limit
from relevan._rate_limit import RetryingAsyncTransport, RetryingTransport

URL = "https://api.dev.relevan.dev/v1/org-1/indexes/products/search"


class _ScriptedTransport(httpx.BaseTransport):
    def __init__(self, retry_after: str) -> None:
        self._responses = [
            httpx.Response(429, headers={"Retry-After": retry_after}),
            httpx.Response(200),
        ]

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return self._responses.pop(0)


class _ScriptedAsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self, retry_after: str) -> None:
        self._responses = [
            httpx.Response(429, headers={"Retry-After": retry_after}),
            httpx.Response(200),
        ]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return self._responses.pop(0)


@pytest.mark.parametrize(
    ("retry_after", "expected_wait"),
    [
        ("3", 3.0),
        ("1e12", 60.0),
        ("3600", 60.0),
        ("inf", 1.0),
        ("-inf", 1.0),
        ("nan", 1.0),
        ("-5", 1.0),
        ("soon", 1.0),
    ],
)
def test_sync_retry_waits_a_capped_finite_time(
    monkeypatch: pytest.MonkeyPatch, retry_after: str, expected_wait: float
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(_rate_limit.time, "sleep", waits.append)
    transport = RetryingTransport(_ScriptedTransport(retry_after))

    response = transport.handle_request(httpx.Request("POST", URL))

    assert response.status_code == 200
    assert waits == [expected_wait]


@pytest.mark.parametrize(
    ("retry_after", "expected_wait"),
    [("1e12", 60.0), ("inf", 1.0), ("nan", 1.0), ("-5", 1.0)],
)
async def test_async_retry_waits_a_capped_finite_time(
    monkeypatch: pytest.MonkeyPatch, retry_after: str, expected_wait: float
) -> None:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(_rate_limit.asyncio, "sleep", record)
    transport = RetryingAsyncTransport(_ScriptedAsyncTransport(retry_after))

    response = await transport.handle_async_request(httpx.Request("POST", URL))

    assert response.status_code == 200
    assert waits == [expected_wait]
