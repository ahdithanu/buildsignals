"""Read-only aggregate inventory of big-box mentions, not verified stores/accounts."""
from collections import Counter

from app.services.brand_intelligence import _contains, _negative_alias_context, _normalize_text

BIG_BOX_KEYS = frozenset({
    "walmart", "target", "costco", "sams_club", "bjs_wholesale", "meijer",
    "home_depot", "lowes", "menards", "ikea", "best_buy", "kohls", "macys",
    "dicks_sporting_goods", "academy_sports", "scheels", "tractor_supply",
    "bass_pro", "cabelas", "floor_and_decor", "hobby_lobby", "michaels",
    "petsmart", "petco", "harbor_freight", "burlington", "tj_maxx", "ross",
    "marshalls", "homegoods", "homesense", "ollies", "total_wine",
})
FIELDS = ("project_name", "description", "proposed_use", "occupancy_type")


def summarize(rows, definitions):
    definitions = [b for b in definitions if b.is_active and b.key in BIG_BOX_KEYS]
    results = {}
    scanned = matched = 0
    for row in rows:
        scanned += 1
        fields = {f: str(row.get(f) or "") for f in FIELDS}
        normalized = {f: _normalize_text(v) for f, v in fields.items()}
        combined = " ".join(normalized.values())
        found_any = False
        for brand in definitions:
            found = False
            for alias in brand.aliases:
                name = _normalize_text(alias.alias)
                if alias.requires_context and not any(
                    _contains(combined, _normalize_text(term)) for term in alias.context_terms
                ):
                    continue
                hits = sum(_contains(normalized[f], name)
                           and not _negative_alias_context(fields[f], name) for f in FIELDS)
                if hits >= alias.minimum_field_matches:
                    found = True
                    break
            if not found:
                continue
            found_any = True
            item = results.setdefault(brand.key, {
                "brand": brand.name, "filing_records": 0, "geocoded_records": 0,
                "stages": Counter(), "states": Counter(), "sources": Counter(),
                "address_keys": set(),
            })
            item["filing_records"] += 1
            lat, lon = row.get("latitude"), row.get("longitude")
            item["geocoded_records"] += int(lat is not None and lon is not None
                and -90 <= lat <= 90 and -180 <= lon <= 180)
            item["stages"][row.get("approval_stage") or "unknown"] += 1
            item["states"][row.get("state") or "unknown"] += 1
            item["sources"][row.get("source_key") or "unknown"] += 1
            if row.get("address"):
                item["address_keys"].add(tuple(_normalize_text(str(row.get(f) or ""))
                    for f in ("address", "city", "state")))
        matched += int(found_any)
    for item in results.values():
        item["distinct_address_keys"] = len(item.pop("address_keys"))
    return {"scanned_active_filings": scanned, "unique_filings_with_mentions": matched,
            "brands_checked": len(definitions), "brands_found": len(results),
            "rows": sorted(results.values(), key=lambda r: (-r["filing_records"], r["brand"]))}
