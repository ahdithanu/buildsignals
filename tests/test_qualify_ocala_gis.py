import json

import pytest

from app.services.ingestion.connectors.base import ConnectorResponseError
from scripts.qualify_ocala_gis import FIELDS, LAYER, MAX_BYTES, qualify, source_definition


class Client:
    def __init__(self):
        self.calls = []
        self.count = 61
        self.features = [{"attributes": {
            "OBJECTID": 1, "PermitNo": "BLD26-1001", "Applied": 1767225600000,
            "Issued": None, "Expired": None, "Status": "IN REVIEW",
            "Subtype": "NEW COMMERCIAL", "APN": "12345-000-00",
        }, "centroid": {"x": -82.1, "y": 29.1, "spatialReference": {"wkid": 4326}}}]

    def get_bytes(self, url, *, params=None, headers=None, max_bytes):
        self.calls.append((url, params, max_bytes))
        if url == LAYER:
            value = {"fields": [{"name": field, "type": "esriFieldTypeString"} for field in FIELDS],
                     "geometryType": "esriGeometryPolygon", "description": "", "copyrightText": "",
                     "advancedQueryCapabilities": {"supportsPagination": True,
                                                    "supportsReturningGeometryCentroid": True}}
        elif params.get("returnCountOnly") == "true":
            value = {"count": self.count}
        else:
            value = {"features": self.features, "spatialReference": {"wkid": 4326}}
        return json.dumps(value).encode(), {}


def test_inactive_definition_and_default_no_requests():
    client = Client()
    assert qualify(http_client=client)["network_requests"] == 0
    assert client.calls == []
    definition = source_definition()
    assert definition["is_active"] is False
    assert definition["rights_verified"] is False
    assert definition["connector"]["page_size"] == 5
    assert "Description" not in definition["connector"]["out_fields"]
    assert "Address" not in definition["connector"]["out_fields"]


def test_live_scope_is_bounded_aggregate_only():
    client = Client()
    result = qualify(live=True, http_client=client)
    assert result["provider_count"] == 61
    assert result["sample_rows"] == result["sample_unique_ids"] == 1
    assert result["sample_valid_wgs84_centroids"] == 1
    assert result["sample_dates"]["applied"]["max"] == "2026-01-01"
    assert len(client.calls) == 3
    assert all(size == MAX_BYTES for _, _, size in client.calls)
    sample = client.calls[-1][1]
    assert sample["outFields"] == ",".join(FIELDS)
    assert sample["resultRecordCount"] == 5
    assert sample["outSR"] == 4326 and sample["returnCentroid"] == "true"
    serialized = json.dumps(result)
    for value in ("BLD26-1001", "12345-000-00", "IN REVIEW", "NEW COMMERCIAL", "-82.1"):
        assert value not in serialized
    assert result["rights_verified"] is False


def test_unrequested_private_fields_fail_closed():
    client = Client()
    client.features[0]["attributes"]["Description"] = "Synthetic Private Person"
    with pytest.raises(ConnectorResponseError, match="reviewed field") as error:
        qualify(live=True, http_client=client)
    assert "Private" not in str(error.value)


def test_sample_record_budget_enforced():
    client = Client()
    client.features *= 6
    with pytest.raises(ConnectorResponseError, match="record scope"):
        qualify(live=True, http_client=client)


@pytest.mark.parametrize("value", [True, -1, None, "61"])
def test_invalid_count(value):
    client = Client()
    client.count = value
    with pytest.raises(ConnectorResponseError, match="provider count"):
        qualify(live=True, http_client=client)


@pytest.mark.parametrize("centroid", [None, {"x": 200, "y": 29},
                                       {"x": -82, "y": 29, "spatialReference": {"wkid": 2237}}])
def test_missing_or_non_wgs84_geometry_not_claimed(centroid):
    client = Client()
    client.features[0]["centroid"] = centroid
    assert qualify(live=True, http_client=client)["sample_valid_wgs84_centroids"] == 0


def test_http_failure_propagates_without_fallback():
    class Forbidden(Client):
        def get_bytes(self, *args, **kwargs):
            self.calls.append(args[0])
            raise ConnectorResponseError("HTTP 403")

    client = Forbidden()
    with pytest.raises(ConnectorResponseError, match="403"):
        qualify(live=True, http_client=client)
    assert client.calls == [LAYER]
