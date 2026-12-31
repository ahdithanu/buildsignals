"""The multipart envelope is bounded before FastAPI parses file parts."""

import asyncio

import pytest

from app.middleware.property_intake_body import (
    MAX_INTAKE_REQUEST_BYTES,
    PropertyIntakeBodyLimitMiddleware,
)


def exercise(chunks, *, headers=(), path="/v1/property-intake/preview", method="POST"):
    reached = []
    sent = []
    incoming = iter(
        [
            {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
            for i, chunk in enumerate(chunks)
        ]
    )

    async def receive():
        return next(incoming)

    async def send(message):
        sent.append(message)

    async def app(scope, receive, send):
        data = bytearray()
        while True:
            message = await receive()
            data.extend(message.get("body", b""))
            if not message.get("more_body"):
                break
        reached.append(bytes(data))

    asyncio.run(
        PropertyIntakeBodyLimitMiddleware(app)(
            {"type": "http", "method": method, "path": path, "headers": list(headers)},
            receive,
            send,
        )
    )
    return reached, sent


@pytest.mark.parametrize("path", ["/v1/property-intake/preview", "/property-intake/commit/"])
def test_chunked_upload_over_limit_never_reaches_multipart_parser(path):
    reached, sent = exercise([b"x" * MAX_INTAKE_REQUEST_BYTES, b"y"], path=path)
    assert not reached
    assert sent[0]["status"] == 413
    assert (b"cache-control", b"no-store") in sent[0]["headers"]


def test_underdeclared_content_length_does_not_bypass_actual_receive_limit():
    reached, sent = exercise(
        [b"x" * MAX_INTAKE_REQUEST_BYTES, b"y"], headers=[(b"content-length", b"1")]
    )
    assert not reached and sent[0]["status"] == 413


def test_oversized_declared_length_refuses_before_receiving_any_body():
    reached, sent = exercise(
        [],
        headers=[
            (b"content-length", str(MAX_INTAKE_REQUEST_BYTES + 1).encode()),
        ],
    )
    assert not reached and sent[0]["status"] == 413


def test_exact_boundary_is_replayed_byte_for_byte():
    reached, sent = exercise([b"x" * (MAX_INTAKE_REQUEST_BYTES - 1), b"y"])
    assert reached == [b"x" * (MAX_INTAKE_REQUEST_BYTES - 1) + b"y"]
    assert not sent


def test_other_routes_are_not_subject_to_this_feature_specific_limit():
    reached, sent = exercise([b"x" * (MAX_INTAKE_REQUEST_BYTES + 1)], path="/unrelated")
    assert len(reached[0]) == MAX_INTAKE_REQUEST_BYTES + 1
    assert not sent


def test_feature_error_responses_cannot_be_publicly_cached():
    sent = []

    async def receive():
        raise AssertionError("GET response should not receive a body")

    async def send(message):
        sent.append(message)

    async def rejected(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [(b"cache-control", b"public, max-age=60")],
            }
        )
        await send({"type": "http.response.body", "body": b"denied"})

    asyncio.run(
        PropertyIntakeBodyLimitMiddleware(rejected)(
            {"type": "http", "method": "GET", "path": "/v1/property-intake/secret"},
            receive,
            send,
        )
    )
    assert sent[0]["status"] == 403
    assert sent[0]["headers"] == [(b"cache-control", b"no-store")]
