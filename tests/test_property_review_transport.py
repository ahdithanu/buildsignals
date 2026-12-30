"""Review updates are bounded before parsing, including chunked envelopes."""

import asyncio

import pytest

from app.middleware.property_intake_body import PropertyIntakeBodyLimitMiddleware
from tests.test_property_intake_transport import exercise

MAXIMUM = 16 * 1024


@pytest.mark.parametrize(
    "path", ["/v1/property-review/property-id", "/property-review/property-id/"]
)
def test_review_chunked_and_underdeclared_body_limits(path):
    reached, sent = exercise(
        [b"x" * MAXIMUM, b"y"],
        path=path,
        method="PUT",
        headers=[(b"content-length", b"1")],
    )
    assert not reached and sent[0]["status"] == 413
    assert (b"cache-control", b"no-store") in sent[0]["headers"]


def test_review_exact_limit_replays_original_bytes():
    reached, sent = exercise(
        [b"x" * (MAXIMUM - 1), b"y"], path="/v1/property-review/p", method="PUT"
    )
    assert reached == [b"x" * (MAXIMUM - 1) + b"y"]
    assert not sent


def test_review_declared_oversize_never_receives_body():
    reached, sent = exercise(
        [],
        path="/v1/property-review/p",
        method="PUT",
        headers=[(b"content-length", str(MAXIMUM + 1).encode())],
    )
    assert not reached and sent[0]["status"] == 413


@pytest.mark.parametrize(
    "method,path", [("GET", "/v1/property-review"), ("PUT", "/property-review/p")]
)
def test_review_errors_override_public_cache(method, path):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message):
        sent.append(message)

    async def rejected(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 422,
                "headers": [(b"cache-control", b"public, max-age=60")],
            }
        )
        await send({"type": "http.response.body", "body": b"denied"})

    asyncio.run(
        PropertyIntakeBodyLimitMiddleware(rejected)(
            {"type": "http", "method": method, "path": path}, receive, send
        )
    )
    assert sent[0]["status"] == 422
    assert sent[0]["headers"] == [(b"cache-control", b"no-store")]
