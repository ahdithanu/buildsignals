"""Brief reads release authentication resources and keep private errors private."""

import asyncio

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.main import app
from app.middleware.property_intake_body import PropertyIntakeBodyLimitMiddleware
from tests.test_property_evidence import auth, register, subject
from tests.test_property_evidence import strict as strict  # noqa: F401


def test_brief_and_both_exports_work_with_one_connection_pool(client, db):
    owner = register(client)
    pid = subject(client, owner, unit_count="0")["id"]
    engine = create_engine(
        db.get_bind().url,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.05,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(bind=engine, autoflush=False)
    checked_out = 0
    maximum = 0

    def checkout(*_args):
        nonlocal checked_out, maximum
        checked_out += 1
        maximum = max(maximum, checked_out)

    def checkin(*_args):
        nonlocal checked_out
        checked_out -= 1

    event.listen(engine, "checkout", checkout)
    event.listen(engine, "checkin", checkin)
    previous = app.dependency_overrides[get_db]

    def bounded():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = bounded
    try:
        response = client.get(f"/v1/property-brief/{pid}", headers=auth(owner))
        assert response.status_code == 200, response.text
        snapshot = response.json()
        assert snapshot["evidence"]["property"]["unit_count"] == 0
        for format in ["markdown", "json"]:
            response = client.get(
                f"/v1/property-brief/{pid}/export",
                headers=auth(owner),
                params={"format": format, "expected_fingerprint": snapshot["snapshot_fingerprint"]},
            )
            assert response.status_code == 200, response.text
            assert response.headers["cache-control"] == "no-store"
            assert snapshot["snapshot_fingerprint"] in response.text
        assert maximum == 1 and checked_out == 0
    finally:
        app.dependency_overrides[get_db] = previous
        engine.dispose()


@pytest.mark.parametrize(
    "path",
    [
        "/v1/property-brief/unavailable-property",
        "/v1/property-brief/unavailable-property/export",
    ],
)
def test_anonymous_brief_reads_are_uncacheable(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "path,status",
    [
        ("/v1/property-brief/p/export", 409),
        ("/property-brief/p/", 404),
        ("/v1/property-brief/p/export", 422),
    ],
)
def test_brief_error_headers_override_public_cache(path, status):
    sent = []

    async def receive():
        pytest.fail("GET should not consume request body")

    async def send(message):
        sent.append(message)

    async def rejected(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(b"cache-control", b"public, max-age=300")],
            }
        )
        await send({"type": "http.response.body", "body": b"private error"})

    asyncio.run(
        PropertyIntakeBodyLimitMiddleware(rejected)(
            {"type": "http", "method": "GET", "path": path}, receive, send
        )
    )
    assert sent[0]["status"] == status
    assert sent[0]["headers"] == [(b"cache-control", b"no-store")]
