"""Parcel bridge PROTOTYPE: from metro signal down to igniting sub-areas, on real
geolocated filings (Bend: 10,500 permits with lat/lon/date/type).

The product chain is: metro model -> hot area -> WHERE in the area is igniting ->
the undeveloped parcels next to it. This prototype builds the middle step (the
hotspot/ignition engine) on real coordinates, and lays out the parcel score that
plugs in once parcel data (boundaries + assessed land value) is loaded.

Hotspot = grid cell (~1 km) whose permit activity is RECENT and ACCELERATING vs its
own past (local onset/surge). Read-only on dealsignal.db; run python -I.
"""
from __future__ import annotations
import json, sqlite3, sys
from collections import defaultdict
from datetime import datetime

DB = sys.argv[1]
SRC = "34c532ce-4892-41cc-88b2-7155c21c16d4"   # Bend planning applications
RECENT = {2023, 2024, 2025}
PRIOR = {2020, 2021, 2022}
GRID = 2   # decimals to round lat/lon (~1.1km lat / ~0.8km lon at 44N)
DEV_TYPES = {"LD", "SPR", "MDS"}   # land-division / site-plan / major dev = new build / frontier


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT latitude, longitude, filed_at, permit_type, address FROM permit_records "
        "WHERE source_id=? AND latitude IS NOT NULL AND filed_at IS NOT NULL", (SRC,)).fetchall()
    con.close()

    cells = defaultdict(lambda: {"recent": 0, "prior": 0, "dev_recent": 0, "types": defaultdict(int),
                                 "lats": [], "lons": [], "last_addr": None, "last_dt": None})
    for lat, lon, filed, ptype, addr in rows:
        try:
            y = datetime.fromisoformat(filed).year
        except ValueError:
            continue
        key = (round(lat, GRID), round(lon, GRID))
        c = cells[key]
        if y in RECENT:
            c["recent"] += 1
            if ptype in DEV_TYPES:
                c["dev_recent"] += 1
            c["types"][ptype] += 1
        elif y in PRIOR:
            c["prior"] += 1
        c["lats"].append(lat); c["lons"].append(lon)
        if c["last_dt"] is None or filed > c["last_dt"]:
            c["last_dt"] = filed; c["last_addr"] = addr

    scored = []
    for key, c in cells.items():
        if c["recent"] < 3:        # ignore noise cells
            continue
        accel = c["recent"] / max(c["prior"], 1)        # local acceleration
        # ignition score: recent intensity (log-ish) x acceleration, bonus for dev/frontier types
        score = c["recent"] * min(accel, 5.0) * (1 + 0.5 * (c["dev_recent"] / c["recent"]))
        dom = max(c["types"].items(), key=lambda kv: kv[1])[0] if c["types"] else "?"
        scored.append({
            "cell": key, "center": [round(sum(c["lats"])/len(c["lats"]), 5), round(sum(c["lons"])/len(c["lons"]), 5)],
            "recent_permits": c["recent"], "prior_permits": c["prior"], "acceleration": round(accel, 2),
            "dev_type_share": round(c["dev_recent"]/c["recent"], 2), "dominant_type": dom,
            "ignition_score": round(score, 1), "sample_address": c["last_addr"]})
    scored.sort(key=lambda r: r["ignition_score"], reverse=True)

    print(f"Bend geolocated permits: {len(rows)} | active cells: {len(scored)}")
    print(f"\nTOP 12 IGNITING SUB-AREAS (recent {min(RECENT)}-{max(RECENT)} vs prior {min(PRIOR)}-{max(PRIOR)}):")
    print(f"{'score':>7} {'recent':>6} {'prior':>5} {'accel':>6} {'dev%':>5} {'type':>5}  center / sample address")
    for r in scored[:12]:
        print(f"{r['ignition_score']:>7.0f} {r['recent_permits']:>6} {r['prior_permits']:>5} "
              f"{r['acceleration']:>6.1f} {r['dev_type_share']:>5.0%} {r['dominant_type']:>5}  "
              f"{r['center'][0]:.4f},{r['center'][1]:.4f}  {(r['sample_address'] or '')[:40]}")
    json.dump({"metro": "Bend, OR", "n_permits": len(rows), "n_active_cells": len(scored),
               "hotspots": scored}, open(sys.argv[2], "w"), indent=2) if len(sys.argv) > 2 else None

    print("\n--- PARCEL SCORE (plugs in once parcel data loads) ---")
    print("parcel_score(p) = ignition_score(cell of p)                 # REAL now (this prototype)")
    print("               + w1 * closeness to the igniting cluster      # needs parcel centroid")
    print("               + w2 * anchor proximity (Target/data center)  # needs anchor-event feed (Tier 1)")
    print("               + w3 * undeveloped(p)  [land>>improvement val] # needs parcel_records.land_value (empty)")
    print("               + w4 * cheap vs neighbors (low $/land now)     # needs assessed values")
    print("Enumerating the actual parcels in a hotspot needs parcel boundaries; the ENGINE that")
    print("finds WHERE to look is the ranked list above, built on real filings.")


if __name__ == "__main__":
    main()
