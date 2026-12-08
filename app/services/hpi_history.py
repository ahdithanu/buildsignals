"""Multi-vintage FHFA HPI history — the backtest input for the appreciation
layer, and ONLY that.

This is deliberately separate from `investment_inputs.py` and the 2025 release
reference. That pipeline is hash-bound (`investment_reference.code_version`
digests `investment_inputs.py`/`investment_model.py`) and its snapshot schema
fixes HPI to exactly {2023, 2025}; the live metro RANKING reads only that pair.
Touching it would invalidate the packaged reference, so nothing here does.

Instead this module packages a 2-year vintage LADDER (…2019, 2021, 2023, 2025)
purely so `appreciation.backtest` can form disjoint, non-overlapping
signal/realized windows and measure whether the same 2-year momentum signal the
ranking uses showed out-of-sample skill. The history artifact is absent by
default — production stays dark (`insufficient_history`) until a separate, gated
FHFA capture packages it. The ranking never reads this.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path

# 2 years = the live price-momentum window (hpi[y]/hpi[y-2]-1), so each ladder
# step is one as-of shift of the exact signal being validated.
VINTAGE_STRIDE = 2
MAX_BYTES = 12_000_000
HISTORY_PATH = Path(__file__).resolve().parents[1] / "data" / "hpi-history-reference.json"
MANIFEST_PATH = HISTORY_PATH.with_suffix(".manifest.json")

_CBSA = re.compile(r"\d{5}", re.ASCII)


def vintage_ladder(latest: int, earliest: int, *, stride: int = VINTAGE_STRIDE) -> tuple[int, ...]:
    """Ascending ladder of annual vintages from `earliest` to `latest` by `stride`."""
    if not (isinstance(latest, int) and isinstance(earliest, int)
            and isinstance(stride, int) and stride >= 1 and earliest <= latest):
        raise ValueError("Invalid vintage ladder bounds")
    return tuple(range(latest, earliest - 1, -stride))[::-1]


def parse_hpi_history(data: bytes, years) -> dict[str, dict[int, float]]:
    """Annual means for complete, unique four-quarter metro series, restricted to
    the requested vintage years. Same contract as `investment_inputs.parse_hpi`,
    but vintage-generic and never writing anywhere the ranking reads."""
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds byte budget")
    wanted = frozenset(years)
    quarters, seen = {}, set()
    for row in csv.reader(io.StringIO(data.decode("utf-8"), newline="")):
        if not row or not any(cell.strip() for cell in row):
            continue
        if len(row) != 6:
            raise ValueError("Expected six FHFA columns")
        _name, cbsa, year, quarter, index, _se = (cell.strip() for cell in row)
        if not _CBSA.fullmatch(cbsa):
            raise ValueError("Invalid CBSA code")
        year, quarter = int(year), int(quarter)
        if quarter not in (1, 2, 3, 4):
            raise ValueError("Invalid HPI quarter")
        key = (cbsa, year, quarter)
        if key in seen:
            raise ValueError("Duplicate HPI quarter")
        seen.add(key)
        if year not in wanted:
            continue
        try:
            value = float(index)
        except ValueError:
            continue
        if math.isfinite(value) and value > 0:
            quarters.setdefault((cbsa, year), {})[quarter] = value
    result: dict[str, dict[int, float]] = {}
    for (cbsa, year), values in sorted(quarters.items()):
        if len(values) == 4:
            result.setdefault(cbsa, {})[year] = math.fsum(values.values()) / 4
    return result


def build_history_snapshot(hpi_by_cbsa: dict[str, dict[int, float]], years) -> dict:
    """Assemble the backtest snapshot: one metro per CBSA that has at least three
    ladder vintages (the minimum for a single disjoint signal/realized window)."""
    ladder = tuple(sorted(years))
    metros = []
    for cbsa in sorted(hpi_by_cbsa):
        hpi = {year: hpi_by_cbsa[cbsa][year] for year in ladder if year in hpi_by_cbsa[cbsa]}
        if len(hpi) >= 3:
            metros.append({"cbsa": cbsa, "hpi": hpi})
    return {"vintages": list(ladder), "stride": VINTAGE_STRIDE, "metros": metros}


def load_history_snapshot(path=HISTORY_PATH, manifest_path=MANIFEST_PATH):
    """Return the packaged multi-vintage snapshot, or None when it is not packaged
    (the default today — the real FHFA capture is a separate, gated step). Reads
    only the fixed data package. Hash-bound: an artifact that does not match its
    manifest sha256, or is malformed, fails closed to None rather than feeding
    unverified history into the gate."""
    try:
        artifact = Path(path).read_bytes()
        manifest = json.loads(Path(manifest_path).read_bytes())
    except (OSError, ValueError):
        return None
    try:
        if hashlib.sha256(artifact).hexdigest() != manifest.get("artifact_sha256"):
            return None
        payload = json.loads(artifact)
    except (ValueError, AttributeError, TypeError):
        return None
    metros = payload.get("metros") if isinstance(payload, dict) else None
    if not isinstance(metros, list) or not metros:
        return None
    normalized = []
    for metro in metros:
        if not isinstance(metro, dict) or not _CBSA.fullmatch(str(metro.get("cbsa", ""))):
            return None
        hpi = {}
        for year, value in (metro.get("hpi") or {}).items():
            try:
                year, value = int(year), float(value)
            except (TypeError, ValueError):
                return None
            if math.isfinite(value) and value > 0:
                hpi[year] = value
        if len(hpi) >= 3:
            normalized.append({"cbsa": metro["cbsa"], "hpi": hpi})
    return {"metros": normalized} if normalized else None
