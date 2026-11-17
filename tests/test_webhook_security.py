"""Webhook subscriptions must not expose server secrets or reach internal hosts."""
from __future__ import annotations

import socket

import pytest
from pydantic import ValidationError

import app.models  # noqa: F401
from app.models.webhook import WebhookDelivery, WebhookSubscription
from app.schemas.webhook import WebhookSubscriptionCreate, WebhookSubscriptionUpdate
from app.services import webhook_service
from app.services.webhook_service import (
    WebhookTransportResponse,
    attempt_webhook_delivery,
    resolve_secret_reference,
    urllib_webhook_transport,
)


def _create(**overrides):
    payload = {
        "name": "Warehouse",
        "target_url": "https://warehouse.example.test/build-signals",
        "event_types": ["deal.created"],
    }
    payload.update(overrides)
    return WebhookSubscriptionCreate(**payload)


def _addrinfo(address: str):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, "", (address, 443))]


# ── signing secret references ───────────────────────────────────────────────

@pytest.mark.parametrize(
    "reference",
    ["env:SECRET_KEY", "vercel:DATABASE_URL", "env:OPENROUTER_API_KEY", "env:PATH", "aws:BUILD_SIGNALS_WEBHOOK_SECRET"],
)
def test_subscription_rejects_secret_reference_outside_webhook_namespace(reference):
    with pytest.raises(ValidationError):
        _create(secret_reference=reference)
    with pytest.raises(ValidationError):
        WebhookSubscriptionUpdate(secret_reference=reference)


@pytest.mark.parametrize(
    "reference",
    ["env:BUILD_SIGNALS_WEBHOOK_SECRET", "vercel:BUILD_SIGNALS_WEBHOOK_ACME_2"],
)
def test_subscription_accepts_secret_reference_in_webhook_namespace(reference):
    assert _create(secret_reference=reference).secret_reference == reference


def test_stored_reference_outside_webhook_namespace_never_resolves(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "application-signing-key")
    monkeypatch.setenv("BUILD_SIGNALS_WEBHOOK_SECRET", "webhook-secret")

    assert resolve_secret_reference("env:SECRET_KEY") is None
    assert resolve_secret_reference("env:BUILD_SIGNALS_WEBHOOK_SECRET") == "webhook-secret"


# ── target URL ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "url",
    [
        "http://warehouse.example.test/hook",
        "file:///etc/passwd",
        "ftp://warehouse.example.test/hook",
        "https://localhost/hook",
        "https://api.localhost/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://192.168.1.10:8443/hook",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/hook",
        "https://user:pass@warehouse.example.test/hook",
    ],
)
def test_subscription_rejects_unsafe_target_url(url):
    with pytest.raises(ValidationError):
        _create(target_url=url)
    with pytest.raises(ValidationError):
        WebhookSubscriptionUpdate(target_url=url)


def test_subscription_accepts_public_https_target_url():
    assert str(_create(target_url="https://8.8.8.8/hook").target_url) == "https://8.8.8.8/hook"


def test_transport_refuses_host_that_resolves_to_private_address(monkeypatch):
    connections = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: _addrinfo("10.1.2.3"))
    monkeypatch.setattr(
        webhook_service, "_PinnedHTTPSConnection", lambda *a, **k: connections.append((a, k)),
    )

    with pytest.raises(RuntimeError, match="non-public"):
        urllib_webhook_transport(
            "https://rebind.example.test/hook", body="{}", headers={}, timeout_seconds=1,
        )
    assert connections == []


@pytest.mark.parametrize("url", ["http://warehouse.example.test/hook", "file:///etc/passwd"])
def test_transport_refuses_stored_non_https_target(monkeypatch, url):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: _addrinfo("8.8.8.8"))

    with pytest.raises(RuntimeError, match="https"):
        urllib_webhook_transport(url, body="{}", headers={}, timeout_seconds=1)


def test_transport_connects_only_to_the_address_it_validated(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 204

        def read(self, _limit):
            return b"ok"

    class FakeConnection:
        def __init__(self, host, connect_address, **kwargs):
            seen.update(host=host, connect_address=connect_address, kwargs=kwargs)

        def request(self, method, path, body=None, headers=None):
            seen.update(method=method, path=path)

        def getresponse(self):
            return FakeResponse()

        def close(self):
            seen["closed"] = True

    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: _addrinfo("8.8.8.8"))
    monkeypatch.setattr(webhook_service, "_PinnedHTTPSConnection", FakeConnection)

    response = urllib_webhook_transport(
        "https://warehouse.example.test:8443/hook?x=1", body="{}", headers={}, timeout_seconds=4,
    )

    assert response == WebhookTransportResponse(status_code=204, body="ok")
    assert seen["host"] == "warehouse.example.test"
    assert seen["connect_address"] == "8.8.8.8"
    assert seen["kwargs"] == {"port": 8443, "timeout": 4}
    assert (seen["method"], seen["path"]) == ("POST", "/hook?x=1")
    assert seen["closed"] is True


# ── unsigned delivery ───────────────────────────────────────────────────────

def test_delivery_is_not_sent_unsigned_when_configured_secret_is_missing(db, monkeypatch):
    monkeypatch.delenv("BUILD_SIGNALS_WEBHOOK_SECRET", raising=False)
    subscription = WebhookSubscription(
        organization_id="org-unsigned",
        name="Signed only",
        target_url="https://example.test/webhook",
        event_types=["deal.created"],
        status="active",
        secret_reference="env:BUILD_SIGNALS_WEBHOOK_SECRET",
    )
    db.add(subscription)
    db.flush()
    delivery = WebhookDelivery(
        organization_id="org-unsigned",
        subscription_id=subscription.id,
        event_type="deal.created",
        event_id="deal-1",
        payload={"deal_id": "deal-1"},
    )
    db.add(delivery)
    db.commit()
    calls = []

    def transport(url, **kwargs):
        calls.append(url)
        return WebhookTransportResponse(status_code=204, body="accepted")

    result = attempt_webhook_delivery(db, delivery_id=delivery.id, transport=transport)

    assert calls == []
    assert result.status == "pending"
    assert result.attempt_count == 1
    assert "signing secret" in result.error_message
    # The error must name the reference, never a secret value.
    assert "env:BUILD_SIGNALS_WEBHOOK_SECRET" in result.error_message
