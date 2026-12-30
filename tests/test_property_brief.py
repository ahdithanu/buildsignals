"""Deterministic briefs preserve evidence and bind each export to its view."""

import pytest

from app.models.property_review import PropertyReview
from tests.test_property_buy_box import save as save_box
from tests.test_property_evidence import auth, claim, register, subject
from tests.test_property_evidence import strict as strict  # noqa: F401


def brief(client, owner, pid):
    response = client.get("/v1/property-brief/" + pid, headers=auth(owner))
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def export(client, owner, pid, fingerprint, format="markdown"):
    return client.get(
        f"/v1/property-brief/{pid}/export",
        headers=auth(owner),
        params={"expected_fingerprint": fingerprint, "format": format},
    )


def review(client, owner, pid, **changes):
    response = client.put(
        "/v1/property-review/" + pid,
        headers=auth(owner),
        json={
            "status": "follow_up",
            "expected_version": 0,
            "note": "Recheck synthetic source",
            "follow_up_date": "2027-01-15",
            **changes,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["review"]


def test_deterministic_missing_zero_and_unconnected_coverage(client, db):
    owner = register(client)
    pid = subject(client, owner, unit_count="0")["id"]
    first = brief(client, owner, pid)
    assert brief(client, owner, pid) == first
    assert first["method"] == "property-brief-v1"
    assert len(first["snapshot_fingerprint"]) == 64
    assert first["review"]["status"] == "unreviewed" and first["review"]["version"] == 0
    assert db.query(PropertyReview).count() == 0
    steps = first["next_steps"]
    assert any(step["code"] == "configure_buy_box" for step in steps)
    assert any(
        step["code"] == "research_missing_fact" and step["fact_key"] == "county" for step in steps
    )
    assert not any(
        step["code"] == "research_missing_fact" and step["fact_key"] == "unit_count"
        for step in steps
    )
    assert {
        "qualify_development_evidence",
        "qualify_financing_evidence",
        "record_review_decision",
    } <= {step["code"] for step in steps}
    assert all(part["status"] == "not_connected" for part in first["evidence"]["coverage"].values())
    assert len(steps) <= 17


@pytest.mark.parametrize(
    "units,county,status,step",
    [
        (24, "Franklin", "fit", None),
        ("", "Franklin", "unknown", "resolve_fit_unknowns"),
        (4, "Franklin", "excluded", "review_recorded_exclusions"),
    ],
)
def test_fit_uses_imported_inputs_and_saved_criteria_not_claims(
    client, units, county, status, step
):
    owner = register(client)
    pid = subject(client, owner, unit_count=units, county=county)["id"]
    assert save_box(client, owner).status_code == 200
    assert claim(client, owner, pid, value=80).status_code == 201
    result = brief(client, owner, pid)
    assert result["evidence"]["recorded_fit"]["status"] == status
    assert result["evidence"]["recorded_fit"]["buy_box_version"] == 1
    assert result["evidence"]["buy_box"]["min_units"] == 20
    if step:
        assert step in {item["code"] for item in result["next_steps"]}
    if units != "":
        assert any(
            item["code"] == "resolve_apparent_difference" and item["fact_key"] == "unit_count"
            for item in result["next_steps"]
        )


def test_source_warnings_aggregated_and_dates_separate(client):
    owner = register(client)
    pid = subject(client, owner, source_reference="", checked_date="")["id"]
    result = claim(
        client,
        owner,
        pid,
        value=30,
        source_reference=None,
        checked_date=None,
        as_of_date="2026-01-01",
    )
    assert result.status_code == 201
    cid = result.json()["claim"]["id"]
    result = brief(client, owner, pid)
    indexed = {item["code"]: item for item in result["next_steps"]}
    for code in ["record_source_reference", "record_checked_date", "confirm_property_match"]:
        assert cid in indexed[code]["claim_ids"]
        assert len([item for item in result["next_steps"] if item["code"] == code]) == 1
    evidence = next(item for item in result["evidence"]["claims"] if item["id"] == cid)
    assert evidence["checked_date"] is None and evidence["as_of_date"] == "2026-01-01"
    assert evidence["independently_verified"] is False


@pytest.mark.parametrize("change", ["review", "buy_box", "claim", "withdrawal"])
def test_export_refuses_any_changed_snapshot(client, change):
    owner = register(client)
    pid = subject(client, owner)["id"]
    created = claim(client, owner, pid)
    assert created.status_code == 201
    cid = created.json()["claim"]["id"]
    displayed = brief(client, owner, pid)
    if change == "review":
        review(client, owner, pid)
    elif change == "buy_box":
        assert save_box(client, owner).status_code == 200
    elif change == "claim":
        assert claim(client, owner, pid, value=40).status_code == 201
    else:
        response = client.post(
            f"/v1/property-evidence/{pid}/claims/{cid}/withdraw",
            headers=auth(owner),
            json={"reason": "Synthetic correction"},
        )
        assert response.status_code == 200
    assert brief(client, owner, pid)["snapshot_fingerprint"] != displayed["snapshot_fingerprint"]
    for format in ["markdown", "json"]:
        response = export(client, owner, pid, displayed["snapshot_fingerprint"], format)
        assert response.status_code == 409 and response.headers["cache-control"] == "no-store"


def test_both_formats_keep_original_withdrawn_sources_review_and_fit(client):
    owner = register(client)
    pid = subject(client, owner)["id"]
    assert save_box(client, owner).status_code == 200
    created = claim(client, owner, pid, as_of_date="2025-12-01")
    cid = created.json()["claim"]["id"]
    response = client.post(
        f"/v1/property-evidence/{pid}/claims/{cid}/withdraw",
        headers=auth(owner),
        json={"reason": "Synthetic correction"},
    )
    assert response.status_code == 200
    saved = review(client, owner, pid)
    displayed = brief(client, owner, pid)
    assert displayed["review"] == saved
    assert any(
        step["code"] == "review_follow_up" and "2027-01-15" in step["explanation"]
        for step in displayed["next_steps"]
    )
    response = export(client, owner, pid, displayed["snapshot_fingerprint"], "json")
    assert response.status_code == 200 and response.json() == displayed
    response = export(client, owner, pid, displayed["snapshot_fingerprint"])
    assert response.status_code == 200 and response.headers["content-type"].startswith(
        "text/markdown"
    )
    assert response.headers["content-disposition"] == 'attachment; filename="property-brief.md"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert (
        displayed["snapshot_fingerprint"] in response.text
        and cid.replace("-", r"\-") in response.text
    )
    assert "Synthetic correction" in response.text and "Recheck synthetic source" in response.text
    assert "2025" in response.text and "original imported" in response.text
    assert "not independently verified" in response.text


def test_markdown_neutralizes_untrusted_notes_and_source_references(client):
    owner = register(client)
    pid = subject(client, owner)["id"]
    attack = "<script>alert(1)</script>\n# forged\n![photo](javascript:alert(1)) https://untrusted.invalid/a [x](https://x.invalid) `code`"
    assert (
        claim(
            client, owner, pid, source_reference=attack, source_name="<img src=x onerror=alert(1)>"
        ).status_code
        == 201
    )
    review(client, owner, pid, note=attack)
    displayed = brief(client, owner, pid)
    raw = export(client, owner, pid, displayed["snapshot_fingerprint"], "json")
    assert raw.status_code == 200 and attack in raw.text.replace("\\n", "\n")
    response = export(client, owner, pid, displayed["snapshot_fingerprint"])
    assert response.status_code == 200
    text = response.text
    assert "<script>" not in text and "<img" not in text and "javascript:" not in text
    assert "\n# forged" not in text and "![photo](" not in text
    assert "https://" not in text and "[x](" not in text and "`code`" not in text
    assert "&lt;script&gt;" in text and r"\# forged" in text and r"https\:\/\/" in text


def test_date_rollover_invalidates_displayed_snapshot(client, monkeypatch):
    from datetime import datetime, timedelta

    owner = register(client)
    pid = subject(client, owner)["id"]
    displayed = brief(client, owner, pid)

    class Tomorrow(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=1)

    monkeypatch.setattr("app.services.property_evidence.datetime", Tomorrow)
    changed = brief(client, owner, pid)
    assert changed["evidence"]["as_of_date"] != displayed["evidence"]["as_of_date"]
    for format in ["markdown", "json"]:
        assert (
            export(client, owner, pid, displayed["snapshot_fingerprint"], format).status_code == 409
        )


def test_read_and_export_leave_underwriting_and_research_unchanged(client, db):
    from app.models.buy_box import BuyBox

    owner = register(client)
    created = client.post(
        "/v1/deals",
        headers=auth(owner),
        json={"name": "Synthetic preserved brief deal", "asking_price": 950000},
    )
    assert created.status_code == 201
    deal_id = created.json()["id"]
    db.add(BuyBox(organization_id=owner["organization_id"], asset_type="multifamily", min_irr=0.15))
    db.commit()
    pid = subject(client, owner)["id"]
    assert save_box(client, owner).status_code == 200
    assert claim(client, owner, pid).status_code == 201
    review(client, owner, pid)
    paths = [
        "/v1/property-intake",
        "/v1/property-buy-box/properties",
        "/v1/property-evidence/" + pid,
        "/v1/property-review",
        "/v1/deals/" + deal_id,
        "/v1/buy-box",
    ]
    before = {path: client.get(path, headers=auth(owner)).json() for path in paths}
    displayed = brief(client, owner, pid)
    for format in ["markdown", "json"]:
        assert (
            export(client, owner, pid, displayed["snapshot_fingerprint"], format).status_code == 200
        )
    assert {path: client.get(path, headers=auth(owner)).json() for path in paths} == before


def test_private_tenant_viewer_demo_and_bad_export_guards(client, monkeypatch):
    from app import config
    from app.services.demo_access import DEMO_ORG_ID, DEMO_USER_ID
    from app.services.security import create_access_token

    owner = register(client)
    foreign = register(client, "foreign")
    pid = subject(client, owner)["id"]
    for path in [
        "/v1/property-brief/" + pid,
        f"/v1/property-brief/{pid}/export?expected_fingerprint={'0' * 64}",
    ]:
        assert client.get(path, headers=auth(foreign)).status_code == 404
        assert client.get(path).status_code == 401
    viewer = register(client, "viewer")
    added = client.post(
        f"/v1/organizations/{owner['organization_id']}/members",
        headers=auth(owner),
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert added.status_code == 201
    switched = client.post(
        "/v1/auth/switch-org",
        headers=auth(viewer),
        json={"organization_id": owner["organization_id"]},
    )
    assert switched.status_code == 200
    reader = switched.json()
    displayed = brief(client, reader, pid)
    for format in ["markdown", "json"]:
        assert (
            export(client, reader, pid, displayed["snapshot_fingerprint"], format).status_code
            == 200
        )
    assert client.get(f"/v1/property-brief/{pid}/export", headers=auth(owner)).status_code == 422
    assert export(client, owner, pid, "bad").status_code == 422
    assert export(client, owner, pid, displayed["snapshot_fingerprint"], "pdf").status_code == 422
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    headers = {
        "Authorization": "Bearer "
        + create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID, demo=True)
    }
    assert client.get("/v1/property-brief/" + pid, headers=headers).status_code == 403
    assert (
        client.get(
            f"/v1/property-brief/{pid}/export?expected_fingerprint={'0' * 64}", headers=headers
        ).status_code
        == 403
    )


def test_markdown_quotes_keep_literal_punctuation_without_entity_artifacts():
    from app.services.property_brief import safe_text

    assert safe_text("O'Connor & Sons <LLC>") == r"O\'Connor &amp; Sons &lt;LLC&gt;"
    assert safe_text('"quoted"') == r"\"quoted\""


def test_markdown_evidence_summary_has_human_facts_sources_and_distinct_dates(client):
    owner = register(client)
    pid = subject(client, owner, unit_count="0")["id"]
    created = claim(
        client,
        owner,
        pid,
        source_name="Synthetic deed",
        source_reference="Synthetic deed page 7",
        checked_date="2026-01-02",
        as_of_date="2025-12-01",
    )
    assert created.status_code == 201
    displayed = brief(client, owner, pid)
    response = export(client, owner, pid, displayed["snapshot_fingerprint"])
    assert response.status_code == 200
    summary = response.text.split("## Evidence summary\n", 1)[1].split(
        "## Workspace review disposition", 1
    )[0]
    assert "### Unit count" in summary and "### Property address" in summary
    assert "Status: Apparent conflicting recorded values" in summary
    assert "- Recorded value: 0" in summary and "- Recorded value: 30" in summary
    assert "### County\n\nStatus: Missing fact\nNo recorded value is shown." in summary
    assert "Source name: Synthetic deed; reference: Synthetic deed page 7" in summary
    assert (
        r"Date checked: 2026\-01\-02; fact as of: 2025\-12\-01; property match: Unconfirmed."
        in summary
    )
    assert "Imported CSV row association; not field-level verification" in summary
    assert "Withdrawn assertions are excluded from active comparison" in summary
    assert (
        "## Full snapshot: sources, conflicts, missing facts and retained history" in response.text
    )
