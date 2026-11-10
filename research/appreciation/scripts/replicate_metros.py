"""Cross-metro replication: does the permit-surge signal lead appreciation, and
does momentum reverse at longer horizons, across ALL metros (not just Bend)?

Design fix vs the single-metro test: rank metros WITHIN each year, so we measure
"did a metro permitting above its own trend, relative to its peers this year,
out-appreciate its peers over the next h years?" That removes the national housing
cycle that confounded Bend. We report the within-year rank information coefficient
(mean Spearman across years) for the permit signal and for momentum, at horizons
1/2/3 years.

Inputs: BPS dir (tb3u{year}.txt, Census metro permit units), FHFA hpi_master.csv.
Join key = CBSA code (FHFA place_id == Census CBSA). Read-only; run python -I.
"""
from __future__ import annotations
import csv, json, math, re, sys
from pathlib import Path
from statistics import mean

BPS_DIR = Path(sys.argv[1])
HPI = Path(sys.argv[2])
BASE_YRS = 3          # trailing years for permit baseline
H_LIST = [1, 2, 3]    # forward horizons (years)
MOM_LAG = 2           # momentum = trailing MOM_LAG-year appreciation
MIN_METROS_PER_YEAR = 30


def load_permits():
    permits = {}  # cbsa -> {year: total_units}
    for f in sorted(BPS_DIR.glob("tb3u*.txt")):
        m = re.search(r"tb3u(\d{4})", f.name)
        if not m:
            continue
        year = int(m.group(1))
        for line in f.read_text(errors="replace").splitlines():
            cm = re.search(r"\b(\d{5})\b", line)
            if not cm:
                continue
            nums = re.findall(r"-?\d[\d,]*", line[cm.end():])
            vals = [int(n.replace(",", "")) for n in nums]
            if len(vals) >= 6:               # Total,1u,2u,3-4,5+,numstruct
                permits.setdefault(cm.group(1), {})[year] = vals[0]
    return permits


def load_hpi_annual():
    q = {}  # place_id -> {(yr,period): index}
    with HPI.open(newline="") as fh:
        for r in csv.DictReader(fh):
            if (r["level"] == "MSA" and r["hpi_flavor"] == "all-transactions"
                    and r["frequency"] == "quarterly"):
                try:
                    q.setdefault(r["place_id"], {})[(int(r["yr"]), int(r["period"]))] = float(r["index_nsa"])
                except (ValueError, KeyError):
                    pass
    ann = {}  # place_id -> {year: mean index that year}
    for pid, d in q.items():
        years = {}
        for (yr, _), v in d.items():
            years.setdefault(yr, []).append(v)
        ann[pid] = {yr: mean(vs) for yr, vs in years.items() if vs}
    return ann


def spearman(pairs):
    a = [p[0] for p in pairs]; b = [p[1] for p in pairs]
    n = len(a)
    if n < 5:
        return None
    def rank(xs):
        order = sorted(range(n), key=lambda i: xs[i])
        rk = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            avg = (i + j) / 2.0
            for k in range(i, j + 1):
                rk[order[k]] = avg
            i = j + 1
        return rk
    ra, rb = rank(a), rank(b)
    ma, mb = mean(ra), mean(rb)
    cov = sum((ra[i]-ma)*(rb[i]-mb) for i in range(n))
    va = math.sqrt(sum((x-ma)**2 for x in ra)); vb = math.sqrt(sum((x-mb)**2 for x in rb))
    return cov/(va*vb) if va and vb else None


def main():
    permits = load_permits()
    hpi = load_hpi_annual()
    common = set(permits) & set(hpi)
    pyears = sorted({y for d in permits.values() for y in d})
    print(f"metros: permits={len(permits)} hpi={len(hpi)} common={len(common)} | permit years {pyears[0]}-{pyears[-1]}")

    # Build observations keyed by (year) -> list of (cbsa, permit_surge, momentum, {h: fwd})
    by_year = {}
    for cbsa in common:
        pm = permits[cbsa]; hp = hpi[cbsa]
        for t in pyears:
            base = [pm.get(t-k) for k in range(1, BASE_YRS+1)]
            if any(b is None or b < 0 for b in base) or t not in pm:
                continue
            bmean = mean(base)
            if bmean <= 0:
                continue
            surge = pm[t] / bmean
            if t not in hp or (t-MOM_LAG) not in hp or hp[t-MOM_LAG] <= 0:
                continue
            momentum = hp[t]/hp[t-MOM_LAG] - 1
            fwd = {}
            for h in H_LIST:
                if (t+h) in hp and hp[t] > 0:
                    fwd[h] = hp[t+h]/hp[t] - 1
            by_year.setdefault(t, []).append((cbsa, surge, momentum, fwd))

    # Within-year rank IC (mean Spearman across years), per horizon, for each signal.
    out = {"design": "within-year cross-sectional rank IC (mean Spearman over years)",
           "baseline_years": BASE_YRS, "momentum_lag_years": MOM_LAG,
           "min_metros_per_year": MIN_METROS_PER_YEAR, "horizons": {}}
    for h in H_LIST:
        permit_ics, mom_ics, partials, rpms, year_ns = [], [], [], [], []
        for t, rows in sorted(by_year.items()):
            sub = [(cb, s, mo, fw[h]) for (cb, s, mo, fw) in rows if h in fw]
            if len(sub) < MIN_METROS_PER_YEAR:
                continue
            pic = spearman([(s, f) for (_, s, _, f) in sub])      # permit vs fwd
            mic = spearman([(mo, f) for (_, _, mo, f) in sub])    # momentum vs fwd
            rpm = spearman([(s, mo) for (_, s, mo, _) in sub])    # permit vs momentum
            if pic is not None and mic is not None and rpm is not None:
                permit_ics.append(pic); mom_ics.append(mic); rpms.append(rpm)
                denom = math.sqrt(max(1e-9, (1-rpm*rpm)*(1-mic*mic)))
                partials.append((pic - mic*rpm)/denom)            # permit vs fwd | momentum
                year_ns.append((t, len(sub)))
        out["horizons"][f"{h}yr"] = {
            "n_years": len(permit_ics),
            "median_metros_per_year": sorted(n for _, n in year_ns)[len(year_ns)//2] if year_ns else 0,
            "permit_surge_rankIC_mean": round(mean(permit_ics), 3) if permit_ics else None,
            "permit_surge_rankIC_pos_years": f"{sum(x>0 for x in permit_ics)}/{len(permit_ics)}" if permit_ics else None,
            "momentum_rankIC_mean": round(mean(mom_ics), 3) if mom_ics else None,
            "momentum_rankIC_pos_years": f"{sum(x>0 for x in mom_ics)}/{len(mom_ics)}" if mom_ics else None,
            "permit_PARTIAL_rankIC_given_momentum": round(mean(partials), 3) if partials else None,
            "permit_partial_pos_years": f"{sum(x>0 for x in partials)}/{len(partials)}" if partials else None,
            "permit_momentum_corr_mean": round(mean(rpms), 3) if rpms else None,
            "years": [t for t, _ in year_ns],
        }
    print(json.dumps(out, indent=2))
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
