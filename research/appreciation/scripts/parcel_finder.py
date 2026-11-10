"""Find acquisition-target parcels near an ignition hotspot, from REAL Deschutes
County assessor/taxlot GIS (public records), enriched with assessed land vs
improvement values, and attach honest listing-check links.

"Can be bought" has no free public feed. So we (1) find candidate lots - large,
near the igniting cluster, and UNDERDEVELOPED (most of their assessed value is in
the LAND, not a building), which is where raw land flips to lots and where an
investor approaches off-market or checks against listings; and (2) for each build
deep-links to Zillow / Realtor / the county record / Google Maps so a human
verifies for-sale status in one click. We do NOT scrape Zillow or Redfin (no
public API, against their terms); a production build uses a licensed feed
(ATTOM / Regrid / MLS-RESO / Zillow Bridge) for actual for-sale + price.

The deepening vs the first pass: we join the county's public Roll Values
(RMV_Land / RMV_Impr / RMV_Total), Improvements (assessor acreage, year built,
property class) and Zoning. The improvement ratio = RMV_Impr / RMV_Total is the
vacant/underdeveloped signal - near 0 is raw land, near 1 is a built-out lot - so
the ranking now favors large, cheap-structure land on the frontier edge instead
of just big lots. All public records; owner names are classified to TYPE only.

Run: python3 parcel_finder.py
"""
from __future__ import annotations
import json, math, urllib.parse, urllib.request
import listings_feed   # pluggable licensed listings adapter (honest no-feed fallback)

TOP_N_ENRICH = 15      # only hit the paid listings feed for the top candidates

BASE = "https://maps.deschutes.org/arcgis/rest/services"
TAXLOTS = f"{BASE}/Dial2_Taxlots/MapServer/0/query"
ROLL    = f"{BASE}/OpenData/TablesFD/MapServer/3/query"   # RMV_Land/Impr/Total, AV
IMPR    = f"{BASE}/OpenData/TablesFD/MapServer/2/query"   # acreage, year built, class
SALES   = f"{BASE}/OpenData/TablesFD/MapServer/9/query"   # last sale date/price
ZONES   = f"{BASE}/Summary_Information/MapServer/0/query"  # ZONE per taxlot (spatial)

# top frontier igniter from the Bend ignition map (27th St cluster, accel 5.5x)
HOT_LAT, HOT_LON = 44.012, -121.271
HALF = 0.011   # ~1.2 km box
P = "Taxlot_Assessor_Account."; M = "dbo_GIS_MAILING."
ENTITY = ("LLC", "L L C", "INC", "LLP", " LP", "CORP", "COMPANY", "CO ", "PARTNER",
          "PROPERTIES", "HOLDING", "DEVELOP", "INVEST", "BUILDERS", "HOMES", "RANCH")
DEV_STRONG = ("LLC", "DEVELOP", "HOLDING", "INVEST", "PROPERTIES", "BUILDERS", "HOMES")
UA = {"User-Agent": "Mozilla/5.0 (research data client)"}


def q(base, params):
    url = base + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def table_by_taxlots(base, taxlots, key="Taxlot", chunk=80):
    """Batch-join a TablesFD table on the Taxlot key, chunked to keep the
    where-clause short. Returns {taxlot: attributes} (first row per taxlot)."""
    out = {}
    tls = [t for t in taxlots if t]
    for i in range(0, len(tls), chunk):
        part = tls[i:i + chunk]
        inlist = ",".join("'" + t.replace("'", "") + "'" for t in part)
        r = q(base, {"where": f"{key} IN ({inlist})", "outFields": "*",
                     "returnGeometry": "false", "f": "json"})
        for f in r.get("features", []):
            a = f["attributes"]
            out.setdefault(a.get(key), a)
    return out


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
    env = {"geometry": json.dumps(geom), "geometryType": "esriGeometryEnvelope",
           "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
           "where": "1=1", "returnGeometry": "true", "resultRecordCount": 300, "f": "json"}
    feats = q(TAXLOTS, {**env, "outFields": "*"}).get("features", [])

    # gather taxlots (deduped - a taxlot can have several polygon parts), then
    # batch-join the assessor tables in a handful of requests
    base_rows = []; seen = set()
    for f in feats:
        a = f["attributes"]; g = f.get("geometry") or {}
        pts = [p for ring in (g.get("rings") or []) for p in ring]
        if not pts:
            continue
        tl = a.get(P+"TAXLOT")
        if tl in seen:
            continue
        seen.add(tl)
        lon = sum(p[0] for p in pts)/len(pts); lat = sum(p[1] for p in pts)/len(pts)
        base_rows.append((a, lat, lon))
    taxlots = [a.get(P+"TAXLOT") for a, _, _ in base_rows]

    roll = table_by_taxlots(ROLL, taxlots)
    impr = table_by_taxlots(IMPR, taxlots)
    sales = table_by_taxlots(SALES, taxlots)
    # zoning joins by TAXLOT on the Development Summary layer (ZONE, UGB)
    zone = table_by_taxlots(ZONES, taxlots, key="TAXLOT")

    cands = []
    for a, lat, lon in base_rows:
        tl = a.get(P+"TAXLOT")
        rv = roll.get(tl, {}); im = impr.get(tl, {}); sl = sales.get(tl, {}); zn = zone.get(tl, {})
        # prefer assessor acreage; fall back to GIS shape area (sq ft -> acres)
        acres = im.get("Land_Size_Acres") or ((a.get(P+"Shape_Area") or 0)/43560.0)
        if acres < 0.5:                      # skip tiny infill slivers
            continue
        rmv_total = rv.get("RMV_Total") or 0
        rmv_land = rv.get("RMV_Land") or 0
        rmv_impr = rv.get("RMV_Impr") or 0
        # improvement ratio: ~0 = raw land, ~1 = built-out. undeveloped = 1 - ratio.
        impr_ratio = (rmv_impr / rmv_total) if rmv_total else None
        undev = 1 - impr_ratio if impr_ratio is not None else 0.6  # unknown -> mild
        dist_km = 111.0 * math.hypot(lat-HOT_LAT, (lon-HOT_LON)*math.cos(math.radians(lat)))
        ot = owner_type(a.get(M+"OWNER"))
        ob = {"entity_dev": 1.0, "entity": 0.7, "trust": 0.4, "individual": 0.2}[ot]
        # land inside a city Urban Growth Boundary is the land that actually
        # converts to lots; farm/forest (EFU) land carries entitlement risk.
        ugb = (zn.get("URBAN_GROWTH_BOUNDARY") or "").strip().upper()
        in_ugb = bool(ugb) and ugb not in ("RURAL", "NONE", "N/A")
        zfac = 1.15 if in_ugb else 0.85
        # score: developable size x proximity x UNDERDEVELOPMENT x UGB tilt x entity tilt.
        # undevelopment is the lead term - that is the sharpening.
        score = min(acres, 20) * (1/(1+dist_km)) * (0.25 + 1.5*undev) * zfac * (0.7 + 0.3*ob)
        vacant = (im.get("Year_Built_1") in (None, "", "0")) and not im.get("Total_Sqft_1")
        cands.append({
            "address": a.get(P+"Address") or "(no situs)", "zip": a.get(P+"Zip"),
            "taxlot": tl, "acct": a.get(M+"ACCOUNT_ID"), "acres": round(acres, 2),
            "subdivision": a.get(P+"Subdivision") or "",
            "zone": zn.get("ZONE") or "", "in_ugb": zn.get("URBAN_GROWTH_BOUNDARY") or "",
            "rmv_land": rmv_land, "rmv_impr": rmv_impr, "rmv_total": rmv_total,
            "impr_ratio": round(impr_ratio, 3) if impr_ratio is not None else None,
            "undeveloped": round(undev, 3), "likely_vacant": bool(vacant),
            "year_built": im.get("Year_Built_1") or None,
            "property_class": im.get("Property_Class") or None,
            "last_sale_price": sl.get("Total_Sales_Price_1") or None,
            "land_per_acre": round(rmv_land/acres) if acres else None,
            "owner_type": ot, "dist_km": round(dist_km, 2), "score": round(score, 3),
            "lat": round(lat, 5), "lon": round(lon, 5),
            "links": links(a.get(P+"Address") or "", a.get(P+"Zip") or "", a.get(M+"ACCOUNT_ID"), lat, lon)})
    cands.sort(key=lambda x: x["score"], reverse=True)

    # enrich the top candidates with a licensed listings feed (for-sale + price).
    # Degrades honestly: with no feed configured every row is marked
    # "no_feed_configured" and the county/search deep-links still carry the human.
    provider = listings_feed.get_provider()
    feed_name = provider.name if provider else "none (no_feed_configured)"
    for c in cands[:TOP_N_ENRICH]:
        street = (c["address"].split(" ", 1)[1] if " " in c["address"] else c["address"])
        c["listing"] = listings_feed.lookup(provider, c["address"], c.get("zip") or "", street_name=street)

    json.dump({"hotspot": [HOT_LAT, HOT_LON], "listings_feed": feed_name,
               "n_parcels_in_area": len(feats),
               "n_candidates": len(cands),
               "fields_note": "RMV_* are public assessor Real Market Values ($); "
                              "impr_ratio=RMV_Impr/RMV_Total (0=raw land, 1=built-out); "
                              "undeveloped=1-impr_ratio drives the ranking.",
               "candidates": cands}, open("parcel-candidates-27thSt.json", "w"), indent=2)

    print(f"Parcels in area: {len(feats)} | candidates (>=0.5 ac): {len(cands)}")
    print(f"Listings feed: {feed_name} (top {TOP_N_ENRICH} enriched)\n")
    hdr = f"{'score':>6} {'acres':>6} {'undev':>5} {'land$':>10} {'dist':>5} {'zone':>6} {'owner':>11}  address"
    print(hdr); print("-"*len(hdr))
    for c in cands[:14]:
        land = f"${c['rmv_land']:,}" if c['rmv_land'] else "-"
        print(f"{c['score']:>6.2f} {c['acres']:>6.1f} {c['undeveloped']:>5.2f} {land:>10} "
              f"{c['dist_km']:>5.2f} {(c['zone'] or '-'):>6} {c['owner_type']:>11}  "
              f"{c['address']:<26} {('[vacant]' if c['likely_vacant'] else '')}")
    if cands:
        t = cands[0]
        lst = t.get("listing", {})
        print(f"\nTop candidate ({t['address']}, {t['acres']} ac, zone {t['zone'] or '?'}, "
              f"undeveloped {t['undeveloped']:.0%}, land RMV ${t['rmv_land']:,}):")
        print(f"  listing        {lst.get('status')}"
              + (f" @ ${lst['list_price']:,.0f} ({lst.get('source')})" if lst.get('list_price') else ""))
        for k, v in t["links"].items():
            if v: print(f"  {k:14} {v}")


if __name__ == "__main__":
    main()
