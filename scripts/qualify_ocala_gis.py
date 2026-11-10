"""Opt-in, contact-free Ocala GIS qualification; never writes to a database."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone

from app.services.ingestion.connectors.arcgis import ArcGISConnector
from app.services.ingestion.connectors.base import ConnectorResponseError, RetryingHttpClient

LAYER = "https://gis.ocalafl.org/arcgis/rest/services/Public/GrowthManagement/FeatureServer/19"
FIELDS = ("OBJECTID", "PermitNo", "Applied", "Subtype", "Status", "APN", "Issued", "Expired")
MAX_BYTES = 1_000_000


def source_definition():
    """Inert proposed scope, not an admitted catalog entry or reuse license."""
    return {
        "key": "ocala_fl_gis_new_building_projects", "adapter": "arcgis",
        "record_type": "permit", "is_active": False, "base_url": LAYER,
        "rights_verified": False,
        "connector": {"page_size": 5, "where": "1=1", "out_fields": ",".join(FIELDS),
                      "order_by_fields": "OBJECTID ASC", "include_geometry": False,
                      "include_centroid": True, "query": {"outSR": 4326}},
    }


class _BoundedClient:
    def __init__(self, client):
        self.client = client

    def get_json(self, url, *, params=None, headers=None):
        if url not in {LAYER, LAYER + "/query"}:
            raise ValueError("Outside reviewed layer")
        body, _ = self.client.get_bytes(url, params=params, headers=headers, max_bytes=MAX_BYTES)
        if len(body) > MAX_BYTES:
            raise ConnectorResponseError("GIS response exceeds byte budget")
        try:
            value = json.loads(body)
        except (ValueError, UnicodeError):
            raise ConnectorResponseError("Invalid GIS JSON") from None
        if not isinstance(value, dict) or "error" in value:
            raise ConnectorResponseError("GIS request failed")
        return value


def _date(value):
    if type(value) not in {int, float} or not math.isfinite(value):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def qualify(*, live=False, http_client=None):
    if not live:
        return {"qualification_only": True, "is_active": False, "network_requests": 0}
    client = _BoundedClient(http_client or RetryingHttpClient(
        timeout=20, max_retries=0, allowed_hosts=frozenset({"gis.ocalafl.org"})))
    meta = client.get_json(LAYER, params={"f": "json"})
    fields = {row.get("name"): row.get("type") for row in meta.get("fields", [])}
    capabilities = meta.get("advancedQueryCapabilities") or {}
    if (not set(FIELDS) <= set(fields) or meta.get("geometryType") != "esriGeometryPolygon"
            or capabilities.get("supportsPagination") is not True
            or capabilities.get("supportsReturningGeometryCentroid") is not True):
        raise ConnectorResponseError("Layer schema or geometry capability changed")
    count = client.get_json(LAYER + "/query", params={
        "f": "json", "where": "1=1", "returnCountOnly": "true", "returnGeometry": "false",
    }).get("count")
    if type(count) is not int or count < 0:
        raise ConnectorResponseError("Invalid provider count")
    page = ArcGISConnector(LAYER, **source_definition()["connector"], http_client=client).fetch()
    rows = page.records
    if len(rows) > 5 or len(rows) > count or any(set(row) - set(FIELDS) - {"centroid"} for row in rows):
        raise ConnectorResponseError("Sample exceeds reviewed field or record scope")
    valid_geo = 0
    for row in rows:
        centroid = row.get("centroid") or {}
        sr = centroid.get("spatialReference") or page.metadata.get("spatial_reference") or {}
        x, y = centroid.get("x"), centroid.get("y")
        if (sr.get("wkid") == 4326 and type(x) in {int, float} and type(y) in {int, float}
                and math.isfinite(x) and math.isfinite(y) and -180 <= x <= 180 and -90 <= y <= 90):
            valid_geo += 1
    dates = {}
    for field in ("Applied", "Issued", "Expired"):
        values = [value for row in rows if (value := _date(row.get(field))) is not None]
        dates[field.lower()] = {"valid": len(values), "min": min(values) if values else None,
                               "max": max(values) if values else None}
    return {
        "qualification_only": True, "is_active": False, "rights_verified": False,
        "provider_count": count, "sample_rows": len(rows),
        "sample_unique_ids": len({row["PermitNo"] for row in rows if row.get("PermitNo")}),
        "sample_nonempty_apn": sum(bool(row.get("APN")) for row in rows),
        "sample_nonempty_subtype": sum(bool(row.get("Subtype")) for row in rows),
        "sample_nonempty_status": sum(bool(row.get("Status")) for row in rows),
        "sample_valid_wgs84_centroids": valid_geo, "sample_dates": dates,
        "sample_is_freshness_census": False,
        "layer_description_present": bool(meta.get("description")),
        "layer_copyright_present": bool(meta.get("copyrightText")),
        "sample_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(qualify(live=args.live), sort_keys=True))
    except Exception:
        print(json.dumps({"qualification_only": True, "is_active": False, "failed": True}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
