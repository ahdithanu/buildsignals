"""Queue dispositions are tenant data, independent of imported facts."""

import pytest

from app.services.rate_limiter import limiter
from tests.test_property_evidence_portability import auth, register, subject


@pytest.fixture(autouse=True)
def clear_limiter():
    limiter.clear()
    yield
    limiter.clear()


def test_review_export_and_child_first_erasure_leave_other_workspace_unchanged(client):
    owner, name = register(client, "Review owner")
    foreign, _ = register(client, "Review outsider")
    pid = subject(client, owner, "100 Synthetic Queue Street")
    other_pid = subject(client, foreign, "200 Synthetic Queue Street")
    for identity, property_id in [(owner, pid), (foreign, other_pid)]:
        response = client.put(
            f"/v1/property-review/{property_id}",
            headers=auth(identity),
            json={
                "status": "follow_up",
                "expected_version": 0,
                "note": "Check the original synthetic ownership document",
                "follow_up_date": "2027-01-12",
            },
        )
        assert response.status_code == 200, response.text
    response = client.get(
        f"/v1/organizations/{owner['organization_id']}/export", headers=auth(owner)
    )
    assert response.status_code == 200, response.text
    reviews = response.json()["property_reviews"]
    assert len(reviews) == 1 and reviews[0]["property_id"] == pid
    assert reviews[0]["status"] == "follow_up"
    assert reviews[0]["follow_up_date"] == "2027-01-12"
    assert reviews[0]["note"] == "Check the original synthetic ownership document"
    assert reviews[0]["version"] == 1
    assert other_pid not in response.text
    response = client.post(
        f"/v1/organizations/{owner['organization_id']}/delete",
        headers=auth(owner),
        json={"confirm": name},
    )
    assert response.status_code == 200, response.text
    assert response.json()["rows_deleted"]["property_reviews"] == 1
    assert response.json()["rows_deleted"]["property_intake_records"] == 1
    response = client.get("/v1/property-review", headers=auth(foreign))
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["property"]["id"] == other_pid
    assert response.json()["items"][0]["review"]["status"] == "follow_up"


@pytest.mark.parametrize(
    "method,path,body,status",
    [
        ("GET", "/v1/property-review", None, 401),
        (
            "PUT",
            "/v1/property-review/unavailable-property",
            {"status": "saved", "expected_version": 0},
            401,
        ),
    ],
)
def test_unauthenticated_review_responses_are_uncacheable(client, method, path, body, status):
    response = client.request(method, path, json=body)
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "no-store"
