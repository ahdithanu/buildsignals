"""Export compact map data: all Bend permit points (recent vs older) + ranked
hotspot cells, for a self-contained HTML map. Read-only; run python -I."""
import json, sqlite3, sys
from collections import defaultdict
from datetime import datetime

DB = sys.argv[1]
SRC = "34c532ce-4892-41cc-88b2-7155c21c16d4"
RECENT = {2023, 2024, 2025}; PRIOR = {2020, 2021, 2022}; GRID = 2
DEV = {"LD", "SPR", "MDS"}

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
rows = con.execute("SELECT latitude, longitude, filed_at, permit_type, address FROM permit_records "
                   "WHERE source_id=? AND latitude IS NOT NULL AND filed_at IS NOT NULL", (SRC,)).fetchall()
con.close()

pts_recent, pts_old = [], []
cells = defaultdict(lambda: {"recent": 0, "prior": 0, "dev": 0, "la": [], "lo": [], "addr": None, "dt": None})
for lat, lon, filed, ptype, addr in rows:
    try:
        y = datetime.fromisoformat(filed).year
    except ValueError:
        continue
    (pts_recent if y in RECENT else pts_old).append([round(lat, 4), round(lon, 4)])
    k = (round(lat, GRID), round(lon, GRID)); c = cells[k]
    if y in RECENT:
        c["recent"] += 1
        if ptype in DEV: c["dev"] += 1
    elif y in PRIOR:
        c["prior"] += 1
    c["la"].append(lat); c["lo"].append(lon)
    if c["dt"] is None or filed > c["dt"]:
        c["dt"] = filed; c["addr"] = addr

hot = []
for k, c in cells.items():
    if c["recent"] < 3:
        continue
    accel = c["recent"] / max(c["prior"], 1)
    score = c["recent"] * min(accel, 5.0) * (1 + 0.5 * c["dev"] / c["recent"])
    # short street label from sample address
    addr = (c["addr"] or "").split(",")[0]
    hot.append({"lat": round(sum(c["la"])/len(c["la"]), 5), "lon": round(sum(c["lo"])/len(c["lo"]), 5),
                "recent": c["recent"], "prior": c["prior"], "accel": round(accel, 2),
                "score": round(score, 1), "addr": addr})
hot.sort(key=lambda h: h["score"], reverse=True)

out = {"metro": "Bend, OR", "n": len(rows), "recent_years": sorted(RECENT), "prior_years": sorted(PRIOR),
       "pts_recent": pts_recent, "pts_old": pts_old, "hotspots": hot}
json.dump(out, open(sys.argv[2], "w"))
print(f"points: recent={len(pts_recent)} old={len(pts_old)} | hotspots={len(hot)} | wrote {sys.argv[2]}")
