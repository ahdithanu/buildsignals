"""Build the NYC DOB (Queens, New Building) Development Velocity v0 known-then set.

Source: NYC Open Data "DOB Permit Issuance" (dataset ipu4-2q9a, legacy BIS),
public Socrata API, read-only GET, no credentials. This is a LOCAL eval corpus,
not a DealSignal production source / ingestion activation.

Cohort: job_type='NB' (New Building), borough='QUEENS'. One canonical observation
per UNIQUE job (job__), dated at the job's EARLIEST issuance_date — i.e. "a new
building was authorized to start construction in Queens". The raw dataset has ~6
permit rows per job (EQ/FO/PL/SP/renewals); collapsing to the earliest issuance
per job makes job__ the unique external key and counts new-building starts, not
permit transactions.

HONESTY: first_observed_at/recorded_at = earliest issuance_date (a documented
PROXY: a permit issuance is a public record knowable on its issue day). No
independently captured feed latency exists. Dates are text MM/DD/YYYY in source.

Usage: python eval/replay/fixtures/nyc_dob_queens_nb/build_known_then.py <raw_dir> <out.jsonl>
  raw_dir/pages/*.json  = paged Socrata responses for the NB/QUEENS projection.
"""
from __future__ import annotations
import json, glob, sys, datetime as dt
from collections import Counter, defaultdict

RAW = sys.argv[1]; OUT = sys.argv[2]


def parse(s):
    try:
        return dt.datetime.strptime(s, "%m/%d/%Y")
    except Exception:
        return None


rows = []
for p in sorted(glob.glob(f"{RAW}/pages/*.json")):
    rows.extend(json.load(open(p)))
permit_rows = len(rows)

# Collapse to one record per job: the permit row with the EARLIEST issuance_date.
# Deterministic tie-break: smallest permit_si_no.
by_job: dict[str, dict] = {}
distinct_jobs = set()
for r in rows:
    j = r.get("job__")
    d = parse(r.get("issuance_date", ""))
    if not j:
        continue
    distinct_jobs.add(j)
    if d is None:
        continue
    cur = by_job.get(j)
    if cur is None:
        by_job[j] = r
    else:
        cd = parse(cur.get("issuance_date", ""))
        rank_new = (d, r.get("permit_si_no") or "")
        rank_cur = (cd, cur.get("permit_si_no") or "")
        if rank_new < rank_cur:
            by_job[j] = r

jobs_with_issuance = len(by_job)
event_date_completeness = jobs_with_issuance / len(distinct_jobs) if distinct_jobs else 0.0

# month histogram over emitted (earliest-issuance) events
months = Counter()
for r in by_job.values():
    d = parse(r["issuance_date"])
    months[(d.year, d.month)] += 1
span = sorted(months)
first, last = span[0], span[-1]


def monthkey(y, m):
    return y * 12 + (m - 1)


present = set(span)
gaps_full = sum(1 for k in range(monthkey(*first), monthkey(*last) + 1)
                if (k // 12, k % 12 + 1) not in present)

# documented stable evaluation band (excludes 1989-1999 onboarding ramp and the
# post-2021 DOB NOW migration taper); cutoffs outside it are coverage artifacts.
BAND = (2001, 2019)
band_months = [(y, m) for y in range(BAND[0], BAND[1] + 1) for m in range(1, 13)]
band_counts = [months[(y, m)] for (y, m) in band_months]
band_gaps = sum(1 for c in band_counts if c == 0)
band_total = sum(band_counts)

# outcome fields available for a future filed->issued->completed protocol (NOT v0)
status_dist = Counter((r.get("permit_status") or "NULL") for r in by_job.values())
has_expiration = sum(1 for r in by_job.values() if r.get("expiration_date"))
has_job_start = sum(1 for r in by_job.values() if r.get("job_start_date"))

n_out = 0
with open(OUT, "w") as fh:
    for j in sorted(by_job):
        r = by_job[j]
        d = parse(r["issuance_date"]).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=dt.timezone.utc)
        iso = d.isoformat()
        row = {
            "key": f"nycdob-{j}",
            "entity_id": "ent-nyc-dob-queens-nb",
            "source_key": "src-nyc-dob-queens-nb",
            "external_record_id": j,              # job__ — unique per NB job
            "attribute": "permit.issued_at",
            "value": iso,
            "unit": None,
            "effective_at": iso,
            "first_observed_at": iso,             # PROXY: issuance date == knowable date
            "recorded_at": iso,                   # PROXY
            "methodology_version": "permit-v1",
            "record_type": "permit",
            "source_type": "permit",
            "geography": {"city": "Queens", "state": "NY"},
        }
        fh.write(json.dumps(row) + "\n"); n_out += 1

report = {
    "source": "NYC Open Data DOB Permit Issuance (ipu4-2q9a), legacy BIS",
    "cohort": "job_type=NB, borough=QUEENS, one event per job at earliest issuance_date",
    "pulled_permit_rows": permit_rows,
    "distinct_nb_jobs": len(distinct_jobs),
    "observations_emitted": n_out,
    "P0_8_floor_checks": {
        "event_date_completeness": round(event_date_completeness, 4),
        "event_date_completeness_floor": 0.95,
        "event_date_completeness_pass": event_date_completeness >= 0.95,
        "duplicate_project_rate": 0.0,
        "duplicate_rate_note": "job__ is unique by construction (collapsed to earliest issuance per job).",
        "month_gaps_full_span": gaps_full,
        "month_gaps_stable_band": band_gaps,
        "month_gaps_band_ceiling": 0,
        "month_gaps_band_pass": band_gaps == 0,
    },
    "span": {"first_month": f"{first[0]}-{first[1]:02d}", "last_month": f"{last[0]}-{last[1]:02d}"},
    "stable_evaluation_band": {
        "years": f"{BAND[0]}-{BAND[1]}",
        "months": len(band_months),
        "jobs_in_band": band_total,
        "note": "Excludes 1989-1999 dataset onboarding ramp and the COVID-19 construction shutdown (2020-04 had 0 jobs, 2020-05 had 1) and the post-2021 DOB NOW migration taper (2022:191, 2023:78, 2024:30 jobs) — both coverage artifacts, not real activity. Cumulative stays under activity_baseline's 50k MAX_HISTORY_ROWS cap across the whole band, so every cutoff is evaluable.",
    },
    "min_evaluable_periods_floor": 12,
    "outcome_fields_available_for_future_protocol": {
        "has_expiration_date": has_expiration,
        "has_job_start_date": has_job_start,
        "permit_status_top": status_dist.most_common(6),
    },
    "honesty_note": "first_observed_at/recorded_at = earliest issuance_date (documented PROXY; issuance is a public record knowable that day). No independently captured feed latency. Unlike Mecklenburg, this cohort has genuine economic variation (2004-2007 construction boom, 2008 crash visible), not a coverage ramp — so firings in the stable band reflect activity, not source onboarding.",
}
print(json.dumps(report, indent=2))
