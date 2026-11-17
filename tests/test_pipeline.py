"""Tests for pipeline stage movement and validation."""
from __future__ import annotations

from tests.conftest import SAMPLE_DEAL


class TestPipeline:
    def test_move_stage_forward(self, client):
        deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
        r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": "qualified"})
        assert r.status_code == 200
        assert client.get(f"/deals/{deal_id}").json()["status"] == "qualified"

    def test_move_stage_sequential(self, client):
        deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
        stages = ["qualified", "underwriting", "ic_review", "loi_sent", "closed"]
        for stage in stages:
            r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": stage})
            assert r.status_code == 200
        assert client.get(f"/deals/{deal_id}").json()["status"] == "closed"

    def test_cannot_move_backward(self, client):
        deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
        client.post(f"/deals/{deal_id}/move-stage", json={"stage": "underwriting"})
        r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": "new"})
        assert r.status_code == 400

    def test_can_move_to_dead_from_any(self, client):
        deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
        r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": "dead"})
        assert r.status_code == 200
        assert client.get(f"/deals/{deal_id}").json()["status"] == "dead"

    def test_invalid_stage_422(self, client):
        deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
        r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": "bogus"})
        assert r.status_code == 422


# ── audit actor ─────────────────────────────────────────────────────────────
# audit_logs.actor_id is a foreign key to users.id. SQLite does not enforce it,
# so these assert the stored value directly: anything that is not a real user id
# (or NULL) fails the insert on PostgreSQL.

def _stage_audit_rows(db, deal_id):
    from app.models.audit_log import AuditLog

    return (
        db.query(AuditLog)
        .filter(AuditLog.entity_id == deal_id, AuditLog.action == "stage_change")
        .all()
    )


def _register_and_login(client, email):
    from app.services.account_lockout import lockout
    from app.services.rate_limiter import limiter

    limiter.clear()
    lockout.clear()
    response = client.post("/auth/register", json={
        "email": email,
        "password": "CorrectHorseBattery42",
        "full_name": "Stage Mover",
        "organization_name": "Stage Movers",
    })
    assert response.status_code == 201, response.text
    identity = response.json()
    return identity, {"Authorization": f"Bearer {identity['access_token']}"}


def test_stage_move_audit_actor_is_null_without_a_signed_in_user(client, db):
    deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]

    r = client.post(f"/deals/{deal_id}/move-stage", json={"stage": "qualified"})

    assert r.status_code == 200
    assert r.json()["changed_by"] == "system"
    [row] = _stage_audit_rows(db, deal_id)
    assert row.actor_id is None


def test_stage_move_records_the_signed_in_user_not_the_client_supplied_name(client, db):
    from app.models.user import User

    _identity, headers = _register_and_login(client, "stage-mover@example.com")
    user = db.query(User).filter(User.email == "stage-mover@example.com").one()
    deal_id = client.post("/deals", json=SAMPLE_DEAL, headers=headers).json()["id"]

    r = client.post(
        f"/deals/{deal_id}/move-stage",
        json={"stage": "qualified", "changed_by": "someone-else@example.com"},
        headers=headers,
    )

    assert r.status_code == 200, r.text
    assert r.json()["changed_by"] == "stage-mover@example.com"
    [row] = _stage_audit_rows(db, deal_id)
    assert row.actor_id == user.id


def test_contact_qualification_auto_advance_audits_without_a_fake_actor(client, db):
    deal_id = client.post("/deals", json=SAMPLE_DEAL).json()["id"]
    contact = client.post(
        f"/deals/{deal_id}/contacts", json={"name": "Pat Owner", "email": "pat@example.com"},
    )
    assert contact.status_code in (200, 201), contact.text

    r = client.patch(f"/contacts/{contact.json()['id']}", json={"status": "qualified"})

    assert r.status_code == 200, r.text
    assert client.get(f"/deals/{deal_id}").json()["status"] == "qualified"
    [row] = _stage_audit_rows(db, deal_id)
    assert row.actor_id is None
