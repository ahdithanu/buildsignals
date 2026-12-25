from __future__ import annotations
import json, glob, sys, datetime as dt
from collections import Counter, defaultdict

RAW = sys.argv[1]; OUT = sys.argv[2]
def ms_to_date(x):
    if x is None: return None
    return dt.datetime.fromtimestamp(x/1000, dt.timezone.utc)

recs=[]
for p in sorted(glob.glob(f"{RAW}/pages/*.json")):
    for f in json.load(open(p)).get("features",[]):
        recs.append(f["attributes"])
total=len(recs)

# ---- quality measurements (P0.8 contract floors enforced by corpus_binding) ----
with_issue=[r for r in recs if r.get("issue_date")]
event_date_completeness = len(with_issue)/total if total else 0.0

def extkey(r):
    return r.get("permit_number") or f"oid-{r.get('objectid')}"

ids=[ extkey(r) for r in with_issue ]
raw_dup_rate = 1 - (len(set(ids))/len(ids)) if ids else 0.0
raw_dup_rows = len(ids) - len(set(ids))

# Dedupe on the natural unique key (permit_number). Duplicate rows are the SAME
# permit appearing twice in the export; a non-unique external_record_id trips the
# counting layer's ambiguous-latest-observation gate (which poisons the whole
# source for a cutoff). Deterministic survivor: latest issue_date, then max
# objectid. This is normalization, not relabeling: the permit_number IS the key.
by_key={}
for r in with_issue:
    k=extkey(r)
    cur=by_key.get(k)
    if cur is None or (r.get("issue_date") or 0, r.get("objectid") or 0) > (cur.get("issue_date") or 0, cur.get("objectid") or 0):
        by_key[k]=r
with_issue=sorted(by_key.values(), key=lambda r: (r.get("issue_date") or 0, r.get("objectid") or 0))
ids=[ extkey(r) for r in with_issue ]
dup_rate = 1 - (len(set(ids))/len(ids)) if ids else 0.0

# monthly histogram over issued events
months=defaultdict(int)
for r in with_issue:
    d=ms_to_date(r["issue_date"]); months[(d.year,d.month)]+=1
span=sorted(months)
def monthkey(y,m): return y*12+m
first,last=span[0],span[-1]
all_months=[(divmod(k,12)[0], divmod(k,12)[1]) for k in range(monthkey(*first), monthkey(*last)+1)]
all_months=[(y,(m if m!=0 else 12)) for (y,m) in [ (divmod(k,12)[0] + (0 if k%12 else -1), (k%12) or 12) for k in range(monthkey(*first), monthkey(*last)+1)]]
# simpler recompute of contiguous months:
months_present=set(span)
start_k=monthkey(*first); end_k=monthkey(*last)
expected=[(k//12 if k%12 else k//12-1, (k%12) or 12) for k in range(start_k,end_k+1)]
month_gaps=sum(1 for ym in expected if ym not in months_present)
n_months=len(expected)

# outcome availability (richer, for future protocol; NOT used by v0 persistence outcome)
finaled=sum(1 for r in with_issue if (r.get("is_finaled")=="Y"))
has_completion=sum(1 for r in with_issue if r.get("completion_date"))
co_required=sum(1 for r in with_issue if (r.get("co_required")=="YES"))
status_dist=Counter((r.get("permit_status") or "NULL") for r in with_issue)
# permit family from permit_number prefix
def fam(r):
    pn=r.get("permit_number") or ""
    return "-".join(pn.split("-")[:2]) if "-" in pn else "OTHER"
fam_dist=Counter(fam(r) for r in with_issue)

# ---- emit canonical-observation known-then JSONL (issuance events only) ----
# HONESTY: first_observed_at == issue_date (public issuance record knowable that
# day). This is a documented PROXY, not an independently captured feed latency.
n_out=0
with open(OUT,"w") as fh:
    for r in with_issue:
        d=ms_to_date(r["issue_date"]).replace(hour=0,minute=0,second=0,microsecond=0)
        iso=d.isoformat()
        ext=r.get("permit_number") or f"oid-{r.get('objectid')}"
        row={
            "key": f"mecknc-{r.get('objectid')}",
            "entity_id": "ent-mecknc",
            "source_key": "src-mecknc-building-permits",
            "external_record_id": ext,
            "attribute": "permit.issued_at",
            "value": iso,
            "unit": None,
            "effective_at": iso,
            "first_observed_at": iso,   # PROXY: issuance date == knowable date
            "recorded_at": iso,         # PROXY
            "methodology_version": "permit-v1",
            "record_type": "permit",
            "source_type": "permit",
            "geography": {"city": "Mecklenburg County", "state": "NC"},
        }
        fh.write(json.dumps(row)+"\n"); n_out+=1

report={
  "source":"Mecklenburg County BuildingPermits_Accela FeatureServer/0",
  "pulled_total_records": total,
  "records_with_issue_date": len(with_issue),
  "observations_emitted": n_out,
  "P0_8_floor_checks":{
     "event_date_completeness": round(event_date_completeness,4),
     "event_date_completeness_floor": 0.95,
     "event_date_completeness_pass": event_date_completeness>=0.95,
     "raw_duplicate_key_rate_before_dedupe": round(raw_dup_rate,4),
     "raw_duplicate_key_rows_before_dedupe": raw_dup_rows,
     "duplicate_project_rate": round(dup_rate,4),
     "duplicate_rate_ceiling": 0.10,
     "duplicate_rate_pass": dup_rate<=0.10,
     "month_gaps": month_gaps,
     "month_gaps_ceiling": 0,
     "month_gaps_pass": month_gaps==0,
  },
  "span":{"first_month":f"{first[0]}-{first[1]:02d}","last_month":f"{last[0]}-{last[1]:02d}","n_months":n_months},
  "evaluable_monthly_cutoffs_estimate": max(0, n_months-6-3),
  "min_evaluable_periods_floor": 12,
  "outcome_fields_available_for_future_protocol":{
     "is_finaled_Y": finaled,
     "has_completion_date": has_completion,
     "co_required_YES": co_required,
  },
  "permit_status_distribution_top": status_dist.most_common(8),
  "permit_family_top": fam_dist.most_common(10),
  "honesty_note":"first_observed_at/recorded_at are set to issue_date (a documented PROXY: a permit issuance is a public record knowable on its issue day). This corpus has NO independently captured feed-latency timestamp, so it reconstructs known-then state from government event dates only. completion_date/is_finaled are captured as a richer FUTURE outcome but are NOT fed into the predeclared v0 'sustained_elevated_activity' outcome (which measures persistence of issuance counts only).",
}
print(json.dumps(report,indent=2))
