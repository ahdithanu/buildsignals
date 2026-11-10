import pytest

from scripts import retail_parcel_refresh as worker


@pytest.mark.parametrize("key", ["collin_county_tx_parcels_nearby_narrow", "miami_dade_fl_property_appraiser_parcels", "orange_county_fl_property_appraiser_parcels"])
def test_bounded_parcel_source_is_incremental_and_private_fields_are_not_requested(key):
    entry = worker.scoped_entry(key, anchor_id="anchor-1", latitude=25.8, longitude=-80.2, radius_miles=1)
    assert entry.record_type == "parcel"
    assert entry.settings["reconciliation_mode"] == "incremental"
    assert entry.settings["schedule_mode"] == "manual"
    config = entry.settings["connector"]
    assert config["query"]["distance"] == 1
    assert config["query"]["units"] == "esriSRUnit_StatuteMile"
    assert config["query"]["inSR"] == 4326
    assert "*" not in config["out_fields"]
    assert all(not m.canonical_field.startswith(("owner", "last_sale")) for m in entry.field_mappings)
    assert "mapID" not in config["out_fields"]
    assert entry.settings["rights_basis"]


@pytest.mark.parametrize("kwargs", [{"radius_miles": 0}, {"radius_miles": 4}, {"latitude": float("nan")}, {"longitude": 181}])
def test_invalid_scopes_fail_before_requests(kwargs):
    args = dict(anchor_id="anchor-1", latitude=25.8, longitude=-80.2, radius_miles=1)
    args.update(kwargs)
    with pytest.raises(ValueError):
        worker.scoped_entry("miami_dade_fl_property_appraiser_parcels", **args)


def test_held_source_is_not_accepted():
    with pytest.raises(ValueError):
        worker.scoped_entry("maricopa_az_parcels", anchor_id="x", latitude=33.4, longitude=-111.9, radius_miles=1)


def test_each_fixed_scope_has_stable_distinct_identity():
    args = dict(anchor_id="anchor-1", latitude=25.8, longitude=-80.2, radius_miles=1)
    first = worker.scoped_entry("miami_dade_fl_property_appraiser_parcels", **args)
    assert first.key == worker.scoped_entry("miami_dade_fl_property_appraiser_parcels", **args).key
    assert first.key != worker.scoped_entry("miami_dade_fl_property_appraiser_parcels", **{**args, "radius_miles": 2}).key
    assert first.key != worker.scoped_entry("miami_dade_fl_property_appraiser_parcels", **{**args, "latitude": 25.9}).key
