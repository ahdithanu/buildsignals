"""Synthetic watchlist acceptance; no external loan data."""

import csv
import io
from datetime import date

import pytest

from app.schemas.loan_watchlist import LoanInput
from app.services.loan_watchlist import months, present

BASE = dict(
    address="100 Synthetic Lane",
    state="OH",
    county="Franklin",
    parcel_id="SYN-1",
    unit_count=20,
    owner_of_record="Synthetic LLC",
    lender="Synthetic Bank",
    origination_date="2020-01-01",
    maturity_date="2027-07-15",
    source="Document SYN-001",
    date_checked="2027-01-15",
    property_match="confirmed",
    source_status="confirmed",
)


def register(client, email="synthetic@example.com"):
    response = client.post(
        "/v1/auth/register",
        json=dict(
            email=email,
            password="Violet-River-391!",
            full_name="Synthetic Reviewer",
            organization_name="Synthetic Research",
        ),
    )
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def create(client, headers, **changes):
    response = client.post("/v1/loan-watchlist", json={**BASE, **changes}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    "maturity,bucket",
    [
        ("2027-07-14", "due_within_6_months"),
        ("2027-07-15", "6_18_months"),
        ("2028-07-15", "6_18_months"),
        ("2028-07-16", "over_18_months"),
        ("2027-01-14", "matured"),
        (None, "missing"),
    ],
)
def test_window_boundaries(maturity, bucket):
    record = LoanInput(**{**BASE, "maturity_date": maturity}).model_dump(mode="json")
    assert present(record, date(2027, 1, 15))["bucket"] == bucket


def test_calendar_month_end():
    assert months(date(2027, 8, 31), 6) == date(2028, 2, 29)
    assert months(date(2026, 8, 31), 6) == date(2027, 2, 28)


@pytest.mark.parametrize(
    "change,status",
    [
        ({"maturity_date": None}, "Missing"),
        ({"source": ""}, "Unconfirmed"),
        ({"date_checked": None}, "Unconfirmed"),
        ({"property_match": "uncertain"}, "Unconfirmed"),
        ({"source_status": "uncertain"}, "Unconfirmed"),
        ({"documents_conflict": True}, "Unconfirmed"),
    ],
)
def test_evidence_cannot_be_assumed(change, status):
    record = LoanInput(**{**BASE, **change}).model_dump(mode="json")
    assert present(record, date(2027, 1, 15))["evidence_status"] == status


def test_api_history_persistence_and_roundtrip(client):
    headers = register(client)
    loan = create(client, headers)
    event = dict(
        type="extension",
        maturity_date="2029-01-15",
        source="Recorded extension SYN-2",
        date_checked="2027-01-16",
        verified=True,
        notes="Synthetic extension",
    )
    response = client.post(f"/v1/loan-watchlist/{loan['id']}/history", json=event, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["current_maturity"] == "2029-01-15"
    assert response.json()["maturity_date"] == BASE["maturity_date"]
    rows = client.get("/v1/loan-watchlist", headers=headers).json()
    assert rows[0]["history"][0]["source"] == event["source"]
    exported = client.get("/v1/loan-watchlist/export", headers=headers)
    assert exported.status_code == 200
    assert event["source"] in exported.text
    for _ in range(2):
        imported = client.post(
            "/v1/loan-watchlist/import", json={"csv": exported.text}, headers=headers
        )
        assert imported.status_code == 200, imported.text
        assert imported.json() == dict(imported=0, duplicates=1, errors=[])
    assert len(client.get("/v1/loan-watchlist", headers=headers).json()) == 1


@pytest.mark.parametrize("kind", ["release", "refinance"])
def test_verified_terminal_events_retained(client, kind):
    headers = register(client)
    loan = create(client, headers)
    event = dict(type=kind, source="Synthetic release", date_checked="2027-01-17", verified=True)
    response = client.post(f"/v1/loan-watchlist/{loan['id']}/history", json=event, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["active"] is False
    assert client.get("/v1/loan-watchlist", headers=headers).json() == []
    assert len(client.get("/v1/loan-watchlist?include_inactive=true", headers=headers).json()) == 1


def test_two_loans_and_tenant_isolation(client):
    headers = register(client)
    first = create(client, headers)
    second = create(client, headers, lender="Other Synthetic Bank")
    assert first["id"] != second["id"]
    foreign = register(client, "other-synthetic@example.com")
    assert client.get("/v1/loan-watchlist", headers=foreign).json() == []
    assert (
        client.post(
            f"/v1/loan-watchlist/{first['id']}/history",
            json=dict(type="assignment"),
            headers=foreign,
        ).status_code
        == 404
    )
    assert len(client.get("/v1/loan-watchlist", headers=headers).json()) == 2


def test_auth_required(client):
    assert client.get("/v1/loan-watchlist").status_code == 401
    assert client.post("/v1/loan-watchlist", json=BASE).status_code == 401


def test_csv_invalid_row_number(client):
    headers = register(client)
    create(client, headers)
    exported = client.get("/v1/loan-watchlist/export", headers=headers).text
    rows = list(csv.DictReader(io.StringIO(exported)))
    rows[0]["unit_count"] = "not-an-integer"
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    response = client.post(
        "/v1/loan-watchlist/import", json={"csv": out.getvalue()}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["errors"][0]["row"] == 2
    assert response.json()["errors"][0]["reason"]


def test_linked_deal_underwriting_unchanged(client):
    from tests.conftest import SAMPLE_DEAL

    headers = register(client)
    response = client.post("/v1/deals", json=SAMPLE_DEAL, headers=headers)
    assert response.status_code == 201, response.text
    before = client.get("/v1/deals/" + response.json()["id"], headers=headers).json()
    create(client, headers, deal_id=before["id"])
    after = client.get("/v1/deals/" + before["id"], headers=headers).json()
    assert before == after


def test_review_patch_and_conflict_csv(client):
    headers = register(client)
    loan = create(client, headers)
    payload = {"review_status": "reviewed"}
    response = client.patch("/v1/loan-watchlist/" + loan["id"], json=payload, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["review_status"] == "reviewed"
    exported = client.get("/v1/loan-watchlist/export", headers=headers).text
    rows = list(csv.DictReader(io.StringIO(exported)))
    rows[0]["maturity_date"] = "2030-01-01"
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    response = client.post(
        "/v1/loan-watchlist/import", json={"csv": out.getvalue()}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["errors"][0]["row"] == 2
    assert "conflict" in response.json()["errors"][0]["reason"].lower()
    assert (
        client.get("/v1/loan-watchlist", headers=headers).json()[0]["current_maturity"]
        == BASE["maturity_date"]
    )


def test_unverified_release_cannot_hide_active_loan(client):
    headers = register(client)
    loan = create(client, headers)
    response = client.post(
        "/v1/loan-watchlist/" + loan["id"] + "/history",
        json=dict(type="release", verified=False, source="Unconfirmed note"),
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["active"] is True


@pytest.mark.parametrize("extra", [True, False])
def test_csv_column_shape_errors_are_reported(client, extra):
    headers = register(client)
    create(client, headers)
    exported = client.get("/v1/loan-watchlist/export", headers=headers).text
    rows = list(csv.reader(io.StringIO(exported)))
    rows[1] = rows[1] + ["unexpected"] if extra else rows[1][:-1]
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    response = client.post(
        "/v1/loan-watchlist/import", headers=headers, json={"csv": out.getvalue()}
    )
    assert response.status_code == 200, response.text
    assert response.json()["errors"][0]["row"] == 2


def test_formula_sources_roundtrip(client):
    headers = register(client)
    formula = '=HYPERLINK("https://example.invalid","source")'
    create(client, headers, source=formula, owner_of_record="'Synthetic owner")
    exported = client.get("/v1/loan-watchlist/export", headers=headers).text
    parsed = list(csv.DictReader(io.StringIO(exported)))[0]
    assert parsed["source"].startswith("'=")
    response = client.post("/v1/loan-watchlist/import", headers=headers, json={"csv": exported})
    assert response.status_code == 200, response.text
    assert response.json()["duplicates"] == 1
    assert client.get("/v1/loan-watchlist", headers=headers).json()[0]["source"] == formula


@pytest.mark.parametrize("missing", ["source", "date_checked"])
def test_verified_event_requires_evidence(client, missing):
    headers = register(client)
    loan = create(client, headers)
    event = dict(
        type="extension",
        verified=True,
        source="Synthetic doc",
        date_checked="2027-02-01",
        maturity_date="2029-01-01",
    )
    event.pop(missing)
    response = client.post(
        "/v1/loan-watchlist/" + loan["id"] + "/history", headers=headers, json=event
    )
    assert response.status_code == 422, response.text


def test_reference_distinguishes_undated_loans(client):
    headers = register(client)
    first = create(client, headers, origination_date=None, loan_reference="SYN-A")
    second = create(client, headers, origination_date=None, loan_reference="SYN-B")
    assert first["id"] != second["id"]


def test_viewer_cannot_mutate(client, db):
    from app.models.organization_membership import MemberRole, OrganizationMembership

    headers = register(client)
    loan = create(client, headers)
    membership = db.query(OrganizationMembership).one()
    membership.role = MemberRole.viewer
    db.commit()
    for method, path, payload in [
        ("post", "", BASE),
        ("patch", "/" + loan["id"], {"review_status": "reviewed"}),
        ("post", "/" + loan["id"] + "/history", {"type": "assignment"}),
        ("post", "/import", {"csv": "anything"}),
    ]:
        response = getattr(client, method)(
            "/v1/loan-watchlist" + path, headers=headers, json=payload
        )
        assert response.status_code == 403, response.text


def test_foreign_link_and_patch_denied(client):
    from tests.conftest import SAMPLE_DEAL

    headers = register(client)
    loan = create(client, headers)
    deal = client.post("/v1/deals", headers=headers, json=SAMPLE_DEAL).json()
    foreign = register(client, "foreign-synthetic@example.com")
    response = client.patch(
        "/v1/loan-watchlist/" + loan["id"], headers=foreign, json={"review_status": "reviewed"}
    )
    assert response.status_code == 404, response.text
    response = client.post(
        "/v1/loan-watchlist", headers=foreign, json={**BASE, "deal_id": deal["id"]}
    )
    assert response.status_code == 409, response.text


def test_ohio_pilot_actual_api_inclusive_dates_units_and_evidence(client):
    headers = register(client)
    records = [
        ("lower", dict(maturity_date="2027-07-15", unit_count=4)),
        ("upper", dict(maturity_date="2028-07-15", unit_count=300)),
        ("day-before", dict(maturity_date="2027-07-14")),
        ("day-after", dict(maturity_date="2028-07-16")),
        ("small", dict(unit_count=3)),
        ("large", dict(unit_count=301)),
        ("unknown-units", dict(unit_count=None)),
        ("other-state", dict(state="PA")),
        ("uncertain-source", dict(source_status="uncertain")),
        ("conflicting", dict(documents_conflict=True)),
        ("missing", dict(maturity_date=None)),
    ]
    for reference, changes in records:
        create(client, headers, loan_reference=reference, **changes)
    response = client.get("/v1/loan-watchlist?as_of=2027-01-15&ohio_pilot=true", headers=headers)
    assert response.status_code == 200
    assert [loan["loan_reference"] for loan in response.json()] == ["lower", "upper"]


def test_org_portability_and_erasure_include_watchlist(client, db):
    from app.models.loan_watchlist import WatchlistLoan
    from tests.test_data_export import _auth, _register

    user = _register(client, email="watchlist-erasure@example.com", org_name="Synthetic erasure")
    headers = _auth(user["access_token"])
    loan = create(client, headers)
    org = user["organization_id"]
    exported = client.get(f"/v1/organizations/{org}/export", headers=headers)
    assert exported.status_code == 200
    assert exported.json()["watchlist_loans"][0]["record"]["source"] == BASE["source"]
    deleted = client.post(
        f"/v1/organizations/{org}/delete", headers=headers, json={"confirm": "Synthetic erasure"}
    )
    assert deleted.status_code == 200
    assert deleted.json()["rows_deleted"]["watchlist_loans"] == 1
    assert db.query(WatchlistLoan).filter_by(id=loan["id"]).count() == 0


def test_verified_extension_cannot_shorten_maturity(client):
    headers = register(client)
    loan = create(client, headers)
    result = client.post(
        f"/v1/loan-watchlist/{loan['id']}/history",
        headers=headers,
        json={
            "type": "extension",
            "verified": True,
            "source": "Synthetic older document",
            "date_checked": "2027-01-15",
            "maturity_date": "2026-01-01",
        },
    )
    assert result.status_code == 422
    assert client.get("/v1/loan-watchlist", headers=headers).json()[0]["history"] == []
