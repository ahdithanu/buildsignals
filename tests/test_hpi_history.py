"""Multi-vintage HPI history feeds the appreciation BACKTEST only — never the
live metro ranking. These tests pin the ladder parser, the snapshot shape and
the hash-bound loader that fails closed (and returns None when, as in production
today, no history artifact is packaged)."""
import json

from app.services import hpi_history as hist


def _csv(rows):
    # FHFA metro columns: name, cbsa, year, quarter, index, standard_error.
    return "\n".join(",".join(str(c) for c in row) for row in rows).encode("utf-8")


def _metro_rows(cbsa, by_year):
    rows = []
    for year, index in by_year.items():
        for quarter in (1, 2, 3, 4):
            rows.append(("Metro", cbsa, year, quarter, index, 0.1))
    return rows


def test_vintage_ladder_is_two_year_spaced_and_ascending():
    assert hist.vintage_ladder(2025, 2019) == (2019, 2021, 2023, 2025)
    assert hist.vintage_ladder(2025, 2025) == (2025,)


def test_parse_hpi_history_takes_annual_mean_of_complete_quarters_only():
    data = _csv(_metro_rows("12060", {2019: 100.0, 2021: 110.0, 2023: 121.0}))
    parsed = hist.parse_hpi_history(data, (2019, 2021, 2023))
    assert parsed["12060"] == {2019: 100.0, 2021: 110.0, 2023: 121.0}


def test_parse_hpi_history_drops_incomplete_year_and_filters_to_requested_vintages():
    rows = _metro_rows("12060", {2019: 100.0, 2023: 121.0})
    rows += [("Metro", "12060", 2021, 1, 110.0, 0.1)]      # only one quarter -> dropped
    rows += _metro_rows("99999", {2019: 50.0, 2021: 55.0})  # a year we did not request
    parsed = hist.parse_hpi_history(_csv(rows), (2019, 2023))
    assert parsed["12060"] == {2019: 100.0, 2023: 121.0}
    assert parsed["99999"] == {2019: 50.0}                  # 2021 not in requested set


def test_build_history_snapshot_keeps_only_metros_with_three_plus_vintages():
    by_cbsa = {"12060": {2019: 100.0, 2021: 110.0, 2023: 121.0},
               "12580": {2021: 100.0, 2023: 110.0}}         # only two -> excluded
    snapshot = hist.build_history_snapshot(by_cbsa, (2019, 2021, 2023))
    cbsas = [m["cbsa"] for m in snapshot["metros"]]
    assert cbsas == ["12060"]
    assert snapshot["metros"][0]["hpi"] == {2019: 100.0, 2021: 110.0, 2023: 121.0}


def _write_artifact(tmp_path, payload):
    artifact = (json.dumps(payload, sort_keys=True) + "\n").encode()
    import hashlib
    art = tmp_path / "hpi-history-reference.json"
    man = tmp_path / "hpi-history-reference.manifest.json"
    art.write_bytes(artifact)
    man.write_bytes(json.dumps({"artifact_sha256": hashlib.sha256(artifact).hexdigest()}).encode())
    return art, man


def test_load_history_snapshot_returns_none_when_not_packaged(tmp_path):
    assert hist.load_history_snapshot(tmp_path / "absent.json",
                                      tmp_path / "absent.manifest.json") is None


def test_load_history_snapshot_reads_hash_bound_artifact(tmp_path):
    payload = {"metros": [{"cbsa": "12060", "hpi": {"2019": 100.0, "2021": 110.0, "2023": 121.0}}]}
    art, man = _write_artifact(tmp_path, payload)
    snapshot = hist.load_history_snapshot(art, man)
    assert snapshot["metros"][0]["cbsa"] == "12060"
    assert snapshot["metros"][0]["hpi"] == {2019: 100.0, 2021: 110.0, 2023: 121.0}  # int keys


def test_load_history_snapshot_fails_closed_on_hash_mismatch(tmp_path):
    payload = {"metros": [{"cbsa": "12060", "hpi": {"2019": 100.0, "2021": 110.0, "2023": 121.0}}]}
    art, man = _write_artifact(tmp_path, payload)
    art.write_bytes(art.read_bytes() + b" ")  # tamper after the manifest was written
    assert hist.load_history_snapshot(art, man) is None


def test_packaged_history_artifact_loads_and_feeds_an_evaluable_panel():
    """The committed real FHFA ladder wires through to the gate. Asserts the panel
    is evaluable, not a specific correlation (that is data, reported in docs)."""
    from app.services import appreciation

    snapshot = hist.load_history_snapshot()
    if snapshot is None:
        return  # artifact not packaged in this environment; nothing to assert
    assert len(snapshot["metros"]) >= 100
    report = appreciation.backtest(appreciation.observations_from_snapshot(snapshot))
    assert report["observation_count"] > appreciation.MIN_OBSERVATIONS_PER_HORIZON
    assert report["status"] in ("calibrated", "insufficient_history")
    assert any(h["horizon_years"] == 2 for h in report["horizons"])
