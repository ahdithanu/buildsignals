"""Does BIG-PROJECT permitting (5+ unit multifamily) predict appreciation beyond
both momentum AND generic total-unit permitting? The quantitative shadow of large
approvals like the SF Safeway -> 848-unit redevelopment.

Signals (within-year cross-sectional, 342 metros):
  total_surge   = total units[t] / mean(total[t-3..t-1])
  big_surge     = 5+ units[t]   / mean(5+[t-3..t-1])      (needs 5+ baseline >= floor)
  big_share_chg = (5+/total)[t] - mean((5+/total)[t-3..t-1])

Decisive stat: partial rank-IC of each big signal vs forward appreciation,
controlling for momentum AND total_surge (second-order partial). Positive => big
projects carry information neither the price trend nor generic permitting has.

Read-only; inputs as args; run python -I.
"""
from __future__ import annotations
import csv, json, math, re, sys
from pathlib import Path
from statistics import mean

BPS_DIR = Path(sys.argv[1]); HPI = Path(sys.argv[2])
BASE_YRS, H_LIST, MOM_LAG, MINMET = 3, [1, 2, 3], 2, 30
BIG_BASE_FLOOR = 10   # min avg 5+ units in baseline to trust the big-surge ratio


def load_permits():
    P = {}  # cbsa -> {year: (total, fiveplus)}
    for f in sorted(BPS_DIR.glob("tb3u*.txt")):
        m = re.search(r"tb3u(\d{4})", f.name)
        if not m:
            continue
        y = int(m.group(1))
        for line in f.read_text(errors="replace").splitlines():
            cm = re.search(r"\b(\d{5})\b", line)
            if not cm:
                continue
            nums = re.findall(r"-?\d[\d,]*", line[cm.end():])
            v = [int(n.replace(",", "")) for n in nums]
            if len(v) >= 6:
                P.setdefault(cm.group(1), {})[y] = (v[0], v[4])  # total, 5+
    return P


def load_hpi_annual():
    q = {}
    with HPI.open(newline="") as fh:
        for r in csv.DictReader(fh):
            if r["level"] == "MSA" and r["hpi_flavor"] == "all-transactions" and r["frequency"] == "quarterly":
                try:
                    q.setdefault(r["place_id"], {}).setdefault(int(r["yr"]), []).append(float(r["index_nsa"]))
                except (ValueError, KeyError):
                    pass
    return {pid: {y: mean(vs) for y, vs in d.items() if vs} for pid, d in q.items()}


def spearman(xs, ys):
    n = len(xs)
    if n < 5:
        return None
    def rank(a):
        order = sorted(range(n), key=lambda i: a[i]); rk = [0.0]*n; i = 0
        while i < n:
            j = i
            while j+1 < n and a[order[j+1]] == a[order[i]]:
                j += 1
            for k in range(i, j+1):
                rk[order[k]] = (i+j)/2.0
            i = j+1
        return rk
    ra, rb = rank(xs), rank(ys); ma, mb = mean(ra), mean(rb)
    cov = sum((ra[i]-ma)*(rb[i]-mb) for i in range(n))
    va = math.sqrt(sum((x-ma)**2 for x in ra)); vb = math.sqrt(sum((x-mb)**2 for x in rb))
    return cov/(va*vb) if va and vb else None


def p1(xy, xz, yz):            # first-order partial r(x,y|z)
    d = math.sqrt(max(1e-9, (1-xz*xz)*(1-yz*yz)))
    return (xy - xz*yz)/d


def main():
    P, H = load_permits(), load_hpi_annual()
    common = sorted(set(P) & set(H))
    years = sorted({y for d in P.values() for y in d})
    by_year = {}
    for cb in common:
        pm, hp = P[cb], H[cb]
        for t in years:
            tb = [pm.get(t-k) for k in range(1, BASE_YRS+1)]
            if any(x is None for x in tb) or t not in pm:
                continue
            tot_base = mean([x[0] for x in tb]); big_base = mean([x[1] for x in tb])
            if tot_base <= 0 or pm[t][0] <= 0:
                continue
            if t not in hp or (t-MOM_LAG) not in hp or hp[t-MOM_LAG] <= 0:
                continue
            tot_surge = pm[t][0]/tot_base
            big_surge = pm[t][1]/big_base if big_base >= BIG_BASE_FLOOR else None
            share_base = mean([x[1]/x[0] if x[0] else 0 for x in tb])
            big_share_chg = (pm[t][1]/pm[t][0]) - share_base
            mom = hp[t]/hp[t-MOM_LAG] - 1
            fwd = {h: hp[t+h]/hp[t]-1 for h in H_LIST if (t+h) in hp}
            by_year.setdefault(t, []).append((tot_surge, big_surge, big_share_chg, mom, fwd))

    out = {"design": "within-year cross-sectional, controls = momentum + total_surge",
           "big_baseline_floor_units": BIG_BASE_FLOOR, "horizons": {}}
    for h in H_LIST:
        acc = {"big_surge": {"raw": [], "p_mom": [], "p_mom_tot": []},
               "big_share_chg": {"raw": [], "p_mom": [], "p_mom_tot": []},
               "total_surge_raw": [], "nyr": []}
        for t, rows in sorted(by_year.items()):
            # big_surge needs non-None; share uses all
            S = [(ts, bs, bc, mo, fw[h]) for (ts, bs, bc, mo, fw) in rows if h in fw]
            sub = [r for r in S if r[1] is not None]
            if len(sub) >= MINMET:
                ts = [r[0] for r in sub]; bs = [r[1] for r in sub]; mo = [r[3] for r in sub]; f = [r[4] for r in sub]
                r_bf, r_bm, r_fm = spearman(bs, f), spearman(bs, mo), spearman(f, mo)
                r_bt, r_tf, r_tm = spearman(bs, ts), spearman(ts, f), spearman(ts, mo)
                if None not in (r_bf, r_bm, r_fm, r_bt, r_tf, r_tm):
                    acc["big_surge"]["raw"].append(r_bf)
                    acc["big_surge"]["p_mom"].append(p1(r_bf, r_bm, r_fm))
                    # control momentum then total: need first-order partials given momentum
                    bf_m = p1(r_bf, r_bm, r_fm); bt_m = p1(r_bt, r_bm, r_tm); tf_m = p1(r_tf, r_tm, r_fm)
                    acc["big_surge"]["p_mom_tot"].append(p1(bf_m, bt_m, tf_m))
                    acc["total_surge_raw"].append(r_tf); acc["nyr"].append((t, len(sub)))
            if len(S) >= MINMET:                     # share signal uses full sample
                ts = [r[0] for r in S]; bc = [r[2] for r in S]; mo = [r[3] for r in S]; f = [r[4] for r in S]
                r_cf, r_cm, r_fm = spearman(bc, f), spearman(bc, mo), spearman(f, mo)
                r_ct, r_tf, r_tm = spearman(bc, ts), spearman(ts, f), spearman(ts, mo)
                if None not in (r_cf, r_cm, r_fm, r_ct, r_tf, r_tm):
                    acc["big_share_chg"]["raw"].append(r_cf)
                    acc["big_share_chg"]["p_mom"].append(p1(r_cf, r_cm, r_fm))
                    cf_m = p1(r_cf, r_cm, r_fm); ct_m = p1(r_ct, r_cm, r_tm); tf_m = p1(r_tf, r_tm, r_fm)
                    acc["big_share_chg"]["p_mom_tot"].append(p1(cf_m, ct_m, tf_m))

        def summ(lst):
            return None if not lst else {"mean": round(mean(lst), 3), "pos_years": f"{sum(x>0 for x in lst)}/{len(lst)}"}
        out["horizons"][f"{h}yr"] = {
            "n_years": len(acc["nyr"]),
            "total_surge_raw_IC": summ(acc["total_surge_raw"]),
            "big_surge": {k: summ(v) for k, v in acc["big_surge"].items()},
            "big_share_chg": {k: summ(v) for k, v in acc["big_share_chg"].items()},
        }
    print(json.dumps(out, indent=2))
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
