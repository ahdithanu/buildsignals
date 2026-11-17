"""Offline application-flow qualification, not live inventory or PostGIS acceptance."""

from uuid import uuid4

from app.models.organization import Organization
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.models.parcel import ParcelFact, ParcelRecord
from app.models.user import User
from app.services.security import create_access_token
from tests.test_nearby_parcels import _admin_headers, _setup_confirmed_signal


def test_ingested_retail_signal_to_saved_parcel_is_tenant_scoped(client, db, tmp_path):
    assert db.bind.dialect.name == "sqlite"
    headers = _admin_headers(db)
    other_org = Organization(id=str(uuid4()), name="Other workspace", slug=str(uuid4()))
    other_user = User(
        id=str(uuid4()), email=f"{uuid4()}@example.test", full_name="Other admin",
        password_hash="unused-token-auth", is_active=True,
    )
    db.add_all([other_org, other_user])
    db.flush()
    db.add(OrganizationMembership(
        organization_id=other_org.id, user_id=other_user.id,
        role=MemberRole.admin, is_default=True,
    ))
    db.commit()
    other_headers = {"Authorization": "Bearer " + create_access_token(
        user_id=other_user.id, org_id=other_org.id,
    )}

    # Only the transport is local: normalization, facts and provenance use the runner.
    path = tmp_path / "assessor.csv"
    path.write_text(
        "id,address,city,state,zip,lat,lon,zoning,land_use,land_value\n"
        "NEAR,300 Main St,Austin,TX,78701,30.2700,-97.7400,CS,Retail,900000\n"
        "FAR,900 Main St,Austin,TX,78701,31.2700,-97.7400,CS,Retail,900000\n"
    )
    mappings = {
        "id": "source_record_id", "address": "address", "city": "city",
        "state": "state", "zip": "postal_code", "lat": "latitude",
        "lon": "longitude", "zoning": "zoning_code", "land_use": "land_use",
        "land_value": "land_value",
    }
    source = client.post("/ingestion/sources", headers=headers, json={
        "key": "flow_local_assessor", "name": "Synthetic local assessor",
        "adapter": "csv", "record_type": "parcel", "jurisdiction": "Travis County",
        "base_url": str(path), "settings": {"connector": {"page_size": 100}},
        "field_mappings": [
            {"source_field": key, "canonical_field": value}
            for key, value in mappings.items()
        ],
    })
    assert source.status_code == 201, source.text
    run = client.post(
        f"/ingestion/sources/{source.json()['id']}/runs", headers=headers,
        json={"max_pages": 1},
    )
    assert run.status_code == 201, run.text
    assert run.json()["status"] == "completed"
    assert run.json()["records_inserted"] == 2
    assert db.query(ParcelRecord).count() == 2

    deal, _, match = _setup_confirmed_signal(client, db, tmp_path, headers=headers)
    before = client.get("/acquisition-map/readiness", headers=headers)
    assert before.status_code == 200, before.text
    assert before.json()["geocoded_parcels"] == 2
    assert before.json()["geocoded_signals"] == 1
    assert before.json()["ready_for_ranked_map"] is True
    initial_searches = before.json()["saved_searches"]
    assert initial_searches > 0  # Existing automatic buyer-lens searches.

    created = client.post(
        f"/deals/{deal['id']}/nearby-parcel-searches", headers=headers,
        json={"anchor_brand_match_id": match.id, "radius_miles": 2, "persona": "investor"},
    )
    assert created.status_code == 201, created.text
    search = created.json()
    assert len(search["candidates"]) == 1
    candidate = search["candidates"][0]
    assert candidate["parcel"]["external_parcel_id"] == "NEAR"
    assert 0 < candidate["distance_miles"] < 2
    assert candidate["facts"]
    assert all(fact["field_path"] and fact["last_verified_at"] for fact in candidate["facts"])
    facts = db.query(ParcelFact).filter_by(parcel_id=candidate["parcel"]["id"]).all()
    assert facts and all(fact.raw_source_record_id for fact in facts)
    assert any("No owner willingness to sell" in caution
               for caution in candidate["explanation"]["cautions"])

    ready = client.get("/acquisition-map/readiness", headers=headers)
    assert ready.json()["ready_for_ranked_map"] is True
    assert ready.json()["saved_searches"] == initial_searches + 1
    assert ready.headers["cache-control"] == "no-store"
    signals = client.get("/acquisition-map/signals", headers=headers)
    assert signals.status_code == 200, signals.text
    assert [item["id"] for item in signals.json()["items"]] == [match.permit_id]
    radar = client.get("/acquisition-radar", headers=headers)
    assert radar.status_code == 200, radar.text
    assert [item["parcel"]["id"] for item in radar.json()["items"]] == [candidate["parcel"]["id"]]
    # Nearby investigation leads are not verified for-sale inventory.
    verified = client.get("/acquisition-radar?availability=verified", headers=headers)
    assert verified.status_code == 200, verified.text
    assert verified.json()["items"] == []
    # A synthetic source without reviewed export policy must fail closed.
    exported = client.post(f"/nearby-parcel-searches/{search['id']}/export", headers=headers)
    assert exported.status_code == 422, exported.text

    reviewed = client.patch(f"/parcel-candidates/{candidate['id']}", headers=headers,
                            json={"review_status": "shortlisted"})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["review_status"] == "shortlisted"
    promoted = client.post(f"/parcel-candidates/{candidate['id']}/opportunity", headers=headers,
                           json={"name": "Retail-adjacent investigation"})
    assert promoted.status_code == 200, promoted.text
    saved_id = promoted.json()["deal"]["id"]
    saved = client.get(f"/deals/{saved_id}", headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["source"] == "nearby_parcel_promotion"
    assert saved.json()["asking_price"] is None

    isolated = client.get("/acquisition-map/readiness", headers=other_headers)
    assert isolated.status_code == 200, isolated.text
    assert isolated.json()["parcels"] == isolated.json()["signals"] == 0
    assert isolated.json()["saved_searches"] == 0
    assert isolated.json()["ready_for_ranked_map"] is False
    for url in ("/acquisition-map/signals", "/acquisition-radar"):
        response = client.get(url, headers=other_headers)
        assert response.status_code == 200, response.text
        assert response.json()["items"] == []
    for url in (f"/deals/{saved_id}", f"/parcels/{candidate['parcel']['id']}",
                f"/deals/{deal['id']}/nearby-parcel-searches"):
        response = client.get(url, headers=other_headers)
        assert response.status_code == 404, response.text
    denied = client.patch(f"/parcel-candidates/{candidate['id']}", headers=other_headers,
                          json={"review_status": "dismissed"})
    assert denied.status_code == 404, denied.text
