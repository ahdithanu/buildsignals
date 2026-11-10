"""Pluggable licensed listings-feed adapter for the parcel finder.

For-sale status and list price require a LICENSED data feed. There is no free
public API for it, and we never scrape Zillow / Redfin / Realtor (against their
terms, and bot-blocked). So this module:

  * implements adapters to the REAL licensed feeds,
  * reads credentials ONLY from environment variables (never hard-coded, never
    logged, never echoed),
  * and, when no feed is configured, returns status "no_feed_configured" so the
    finder degrades honestly to county-record + search deep-links instead of
    inventing listing data.

Division of labor (so we do not overclaim what each feed gives):
  * MLS for-sale + list price  -> a RESO Web API feed (an MLS board), or the
    Zillow Bridge Data Output API (RESO-formatted). These are the only sources of
    live "is it on the market, and for how much".
  * Assessed / AVM value context -> ATTOM property detail. NOT a for-sale source;
    it enriches value only (for_sale stays unknown).

Env vars (set whichever feed you license):
  RESO_BASE_URL   e.g. https://api.mlsgrid.com/v2   (OData Web API root)
  RESO_TOKEN      bearer token for that MLS
  BRIDGE_DATASET  Zillow Bridge dataset name (e.g. an MLS slug)
  BRIDGE_TOKEN    Zillow Bridge server token
  ATTOM_API_KEY   ATTOM gateway key (value enrichment only)

Implemented to each provider's documented request shape. UNVERIFIED against a
live key in this repo (no credentials here); run against your own key to confirm
field mappings, which vary by MLS. Read-only GETs; no writes, no account changes.
"""
from __future__ import annotations
import json, os, urllib.parse, urllib.request
from dataclasses import dataclass, asdict
from typing import Optional

UA = {"User-Agent": "Mozilla/5.0 (research data client)", "Accept": "application/json"}
TIMEOUT = 30


@dataclass
class Listing:
    status: str                      # for_sale | not_listed | unknown | no_feed_configured | error
    source: Optional[str] = None     # which feed answered
    list_price: Optional[float] = None
    mls_status: Optional[str] = None
    mls_id: Optional[str] = None
    as_of: Optional[str] = None
    assessed_or_avm: Optional[float] = None   # value context (ATTOM), not a price
    url: Optional[str] = None
    note: Optional[str] = None

    def dict(self):
        return {k: v for k, v in asdict(self).items() if v is not None}


def _get(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode())


# --- providers ---------------------------------------------------------------

class ResoProvider:
    """RESO Web API (OData) - an MLS board's live listings. The real for-sale
    source. Filters vary by MLS; the default is a conservative address match."""
    name = "reso"

    def __init__(self, base, token):
        self.base = base.rstrip("/"); self.token = token

    def lookup(self, address, postal, street_name=None, **_):
        # OData: active listings whose PostalCode matches and street name contains.
        clauses = ["StandardStatus eq 'Active'"]
        if postal:
            clauses.append(f"PostalCode eq '{postal}'")
        if street_name:
            sn = street_name.replace("'", "")
            clauses.append(f"contains(UnparsedAddress,'{sn}')")
        flt = " and ".join(clauses)
        params = {"$filter": flt, "$top": "5",
                  "$select": "ListingKey,ListPrice,StandardStatus,UnparsedAddress,ModificationTimestamp"}
        url = f"{self.base}/Property?" + urllib.parse.urlencode(params)
        data = _get(url, {"Authorization": f"Bearer {self.token}"})
        rows = data.get("value") or []
        if not rows:
            return Listing(status="not_listed", source=self.name)
        r = rows[0]
        return Listing(status="for_sale", source=self.name,
                       list_price=r.get("ListPrice"), mls_status=r.get("StandardStatus"),
                       mls_id=r.get("ListingKey"), as_of=r.get("ModificationTimestamp"),
                       url=None, note=r.get("UnparsedAddress"))


class BridgeProvider:
    """Zillow Bridge Data Output API (RESO-formatted). access_token as a query
    param; dataset identifies the MLS."""
    name = "bridge"

    def __init__(self, dataset, token):
        self.dataset = dataset; self.token = token

    def lookup(self, address, postal, street_name=None, **_):
        clauses = ["StandardStatus eq 'Active'"]
        if postal:
            clauses.append(f"PostalCode eq '{postal}'")
        if street_name:
            clauses.append(f"contains(UnparsedAddress,'{street_name.replace(chr(39),'')}')")
        params = {"access_token": self.token, "$filter": " and ".join(clauses), "$top": "5"}
        url = f"https://api.bridgedataoutput.com/api/v2/OData/{self.dataset}/Property?" + urllib.parse.urlencode(params)
        data = _get(url)
        rows = data.get("value") or []
        if not rows:
            return Listing(status="not_listed", source=self.name)
        r = rows[0]
        return Listing(status="for_sale", source=self.name,
                       list_price=r.get("ListPrice"), mls_status=r.get("StandardStatus"),
                       mls_id=r.get("ListingKey"), as_of=r.get("ModificationTimestamp"),
                       note=r.get("UnparsedAddress"))


class AttomProvider:
    """ATTOM property detail - value/AVM context ONLY. Not a for-sale source, so
    for_sale status stays unknown; it fills assessed_or_avm for ranking context."""
    name = "attom"

    def __init__(self, key):
        self.key = key

    def lookup(self, address, postal, **_):
        full = f"{address}, Bend, OR {postal}".strip()
        url = ("https://api.gateway.attomdata.com/propertyapi/v1.0.0/property/detail?"
               + urllib.parse.urlencode({"address": full}))
        data = _get(url, {"apikey": self.key})
        props = data.get("property") or []
        if not props:
            return Listing(status="unknown", source=self.name, note="no ATTOM match")
        a = props[0]
        avm = (((a.get("avm") or {}).get("amount") or {}).get("value"))
        assessed = (((a.get("assessment") or {}).get("assessed") or {}).get("assdttlvalue"))
        return Listing(status="unknown", source=self.name,
                       assessed_or_avm=avm or assessed,
                       note="ATTOM gives value context, not MLS for-sale status")


def get_provider():
    """Pick a configured feed by env, in priority order. None -> no feed."""
    if os.environ.get("RESO_BASE_URL") and os.environ.get("RESO_TOKEN"):
        return ResoProvider(os.environ["RESO_BASE_URL"], os.environ["RESO_TOKEN"])
    if os.environ.get("BRIDGE_DATASET") and os.environ.get("BRIDGE_TOKEN"):
        return BridgeProvider(os.environ["BRIDGE_DATASET"], os.environ["BRIDGE_TOKEN"])
    if os.environ.get("ATTOM_API_KEY"):
        return AttomProvider(os.environ["ATTOM_API_KEY"])
    return None


def lookup(provider, address, postal, street_name=None):
    """Safe wrapper: never raises, never fabricates a for-sale. Returns a dict."""
    if provider is None:
        return Listing(status="no_feed_configured",
                       note="set RESO_*, BRIDGE_* or ATTOM_API_KEY to enrich").dict()
    try:
        return provider.lookup(address=address, postal=postal, street_name=street_name).dict()
    except Exception as e:                      # honest error, no secrets
        return Listing(status="error", source=getattr(provider, "name", None),
                       note=f"{type(e).__name__}").dict()


if __name__ == "__main__":
    p = get_provider()
    print("active listings feed:", p.name if p else "NONE (no_feed_configured)")
    print(json.dumps(lookup(p, "60901 27TH ST", "97702", street_name="27TH"), indent=2))
