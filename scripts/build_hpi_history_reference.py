"""Package the multi-vintage HPI history artifact for the appreciation backtest.

GATED CAPTURE — not run as part of ordinary development. It performs one bounded
read-only fetch of the public FHFA metro HPI file (the same official source and
host the 2025 reference already uses) and writes a hash-bound history artifact +
manifest to app/data/. It touches nothing the live ranking reads: no change to
investment_inputs.py, investment_model.py or the 2025 reference.

Requires --capture-official to authorize the single bounded fetch. Writes
exclusively (never overwrites an existing capture).

    python3 scripts/build_hpi_history_reference.py --capture-official \
        --latest 2025 --earliest 2009
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import hpi_history, investment_inputs
from app.services.ingestion.connectors.base import RetryingHttpClient


def build_history_reference(*, latest: int, earliest: int, http_client=None) -> dict:
    target, manifest_path = hpi_history.HISTORY_PATH, hpi_history.MANIFEST_PATH
    if target.exists() or manifest_path.exists():
        raise FileExistsError("HPI history reference already exists; preserve the original capture")
    years = hpi_history.vintage_ladder(latest, earliest)
    client = http_client or RetryingHttpClient(
        timeout=20, max_retries=0, allowed_hosts=investment_inputs.OFFICIAL_HOSTS)
    data, _headers = client.get_bytes(investment_inputs.HPI_URL, max_bytes=hpi_history.MAX_BYTES,
                                      headers={"Accept": "text/csv,text/plain"})
    parsed = hpi_history.parse_hpi_history(data, years)
    snapshot = hpi_history.build_history_snapshot(parsed, years)
    payload = {
        "vintages": list(years),
        "stride": hpi_history.VINTAGE_STRIDE,
        "source": {"url": investment_inputs.HPI_URL,
                   "sha256": hashlib.sha256(data).hexdigest()},
        "metros": snapshot["metros"],
    }
    artifact = (json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
    manifest = (json.dumps({"artifact_filename": target.name,
                            "artifact_sha256": hashlib.sha256(artifact).hexdigest()},
                           sort_keys=True, indent=2) + "\n").encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(artifact)
    with manifest_path.open("xb") as stream:
        stream.write(manifest)
    loaded = hpi_history.load_history_snapshot()
    if loaded is None:
        raise RuntimeError("Wrote an artifact that fails its own hash-bound loader")
    return {"artifact_path": str(target), "manifest_path": str(manifest_path),
            "vintages": list(years), "metro_count": len(loaded["metros"]),
            "source_sha256": payload["source"]["sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-official", action="store_true", required=True,
                        help="Authorize one bounded read-only fetch of the official FHFA HPI file")
    parser.add_argument("--latest", type=int, default=2025)
    parser.add_argument("--earliest", type=int, default=2009)
    args = parser.parse_args()
    print(json.dumps(build_history_reference(latest=args.latest, earliest=args.earliest),
                     sort_keys=True))


if __name__ == "__main__":
    main()
