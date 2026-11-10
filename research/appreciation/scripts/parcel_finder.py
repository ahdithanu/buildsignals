"""Find acquisition-target parcels near an ignition hotspot, from REAL Deschutes
County assessor/taxlot GIS (public records), and attach honest listing-check links.

"Can be bought" has no free public feed. So we (1) find the candidate lots -
large, near the igniting cluster, held by an entity (LLC/Inc/Dev) rather than a
homeowner, which an investor approaches off-market or checks against listings; and
(2) for each, build deep-links to Zillow / Realtor / the county record / Google
Maps so a human verifies for-sale status in one click. We do NOT scrape Zillow or
Redfin (no public API, against their terms); a production build uses a licensed
feed (ATTOM / Regrid / MLS-RESO / Zillow Bridge) for actual for-sale + price.

Public records only. Owner names are public assessor data; we classify owner TYPE
and keep personal detail out of the ranked output. Run: python3 parcel_finder.py
"""
from __future__ import annotations
import json, math, urllib.parse, urllib.request

TAXLOTS = "https://maps.deschutes.org/arcgis/rest/services/Dial2_Taxlots/MapServer/0/query"
# top frontier igniter from the Bend ignition map (27th St cluster, accel 5.5x)
HOT_LAT, HOT_LON = 44.012, -121.271
HALF = 0.011   # ~1.2 km box
P = "Taxlot_Assessor_Account."; M = "dbo_GIS_MAILING."
ENTITY = ("LLC", "L L C", "INC", "LLP", " LP", "CORP", "COMPANY", "CO ", "PARTNER",
          "PROPERTIES", "HOLDING", "DEVELOP", "INVEST", "BUILDERS", "HOMES", "RANCH")
DEV_STRONG = ("LLC", "DEVELOP", "HOLDING", "INVEST", "PROPERTIES", "BUILDERS", "HOMES")


def q(params):
    url = TAXLOTS + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research data client)"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read().decode())


def owner_type(owner):
    o = (owner or "").upper()
    if any(k in o for k in DEV_STRONG):
        return "entity_dev"
    if any(k in o for k in ENTITY):
        return "entity"
    if "TRUST" in o:
        return "trust"
    return "individual"


def links(addr, zip_, acct, lat, lon):
    a = urllib.parse.quote(f"{addr}, Bend, OR {zip_}")
    return {
        "zillow": f"https://www.zillow.com/homes/{a}_rb/",
        "realtor": f"https://www.realtor.com/realestateandhomes-search/{urllib.parse.quote(addr+' Bend OR '+str(zip_))}",
        "county_record": f"https://dial.deschutes.org/Real/Index/{acct}" if acct else None,
        "map": f"https://www.google.com/maps/search/?api=1&query={lat},{lon}",
    }


def main():
    geom = {"xmin": HOT_LON-HALF, "ymin": HOT_LAT-HALF, "xmax": HOT_LON+HALF,
            "ymax": HOT_LAT+HALF, "spatialReference": {"wkid": 4326}}
    data = q({"geometry": json.dumps(geom), "geometryType": "esriGeometryEnvelope",
              "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
              "where": "1=1", "outFields": "*", "returnGeometry": "true",
              "resultRecordCount": 200, "f": "json"})
    feats = data.get("features", [])
    cands = []
    for f in feats:
        a = f["attributes"]; g = f.get("geometry") or {}
        rings = g.get("rings") or []
        pts = [p for ring in rings for p in ring]
        if not pts:
            continue
        lon = sum(p[0] for p in pts)/len(pts); lat = sum(p[1] for p in pts)/len(pts)
        acres = (a.get(P+"Shape_Area") or 0) / 43560.0
        if acres < 0.5:          # skip tiny infill slivers; we want developable land
            continue
        dist_km = 111.0 * math.hypot(lat-HOT_LAT, (lon-HOT_LON)*math.cos(math.radians(lat)))
        ot = owner_type(a.get(M+"OWNER"))
        ob = {"entity_dev": 1.0, "entity": 0.7, "trust": 0.4, "individual": 0.2}[ot]
        score = min(acres, 20) * (1/(1+dist_km)) * (0.5+ob)
        cands.append({
            "address": a.get(P+"Address") or "(no situs)", "zip": a.get(P+"Zip"),
            "taxlot": a.get(P+"TAXLOT"), "acct": a.get(M+"ACCOUNT_ID"),
            "acres": round(acres, 2), "subdivision": a.get(P+"Subdivision") or "",
            "owner_type": ot, "dist_km": round(dist_km, 2), "score": round(score, 3),
            "lat": round(lat, 5), "lon": round(lon, 5),
            "links": links(a.get(P+"Address") or "", a.get(P+"Zip") or "", a.get(M+"ACCOUNT_ID"), lat, lon)})
    cands.sort(key=lambda x: x["score"], reverse=True)
    json.dump({"hotspot": [HOT_LAT, HOT_LON], "n_parcels_in_area": len(feats),
               "candidates": cands}, open("parcel-candidates-27thSt.json", "w"), indent=2)

    print(f"Parcels in area: {len(feats)} | acquisition candidates (>=0.5 ac): {len(cands)}\n")
    print(f"{'score':>6} {'acres':>6} {'dist_km':>7} {'owner':>11}  address  [subdivision]")
    for c in cands[:12]:
        print(f"{c['score']:>6.2f} {c['acres']:>6.1f} {c['dist_km']:>7.2f} {c['owner_type']:>11}  "
              f"{c['address']:<26} {('['+c['subdivision']+']') if c['subdivision'] else ''}")
    if cands:
        t = cands[0]
        print(f"\nTop candidate deep-links ({t['address']}, {t['acres']} ac):")
        for k, v in t["links"].items():
            if v: print(f"  {k:14} {v}")


if __name__ == "__main__":
    main()
