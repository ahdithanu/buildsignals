"""BuildSignals Appreciation Model v0.1 (metro, cross-sectional).

Combines the two signals validated in step 1:
  - price momentum  (trailing 2yr HPI appreciation)  -- strong base, rank-IC ~0.6
  - total permit surge (units[t]/mean(units[t-3..t-1])) -- +0.22 INDEPENDENT of momentum

Score = transparent blend of their cross-sectional percentiles (NOT fitted to the
outcome -- a fixed 0.70/0.30 starting weight, to be tuned later under a holdout).
Output ranks metros by expected forward appreciation; every row shows its two
component percentiles so nothing hides in a black box.

Validation is genuinely out-of-sample: permit data ends 2018, HPI runs to 2026, so
we rank as of a past year and read off what those metros ACTUALLY did next. We
report the long-short decile spread (top-decile minus bottom-decile realized
forward appreciation) -- the money metric -- across as-of years.

Honest bounds: one era (2012-2021 forward windows, no cross-sectional downturn);
appraisal-based HPI lags true prices; metro-level only; a LIVE ranking needs a
current permit feed (ours stops at 2018 -- that gap is exactly the ingestion layer).
Read-only; inputs as args; run python -I.
"""
from __future__ import annotations
import csv, json, math, re, sys
from pathlib import Path
from statistics import mean

BPS_DIR = Path(sys.argv[1]); HPI = Path(sys.argv[2]); OUTDIR = Path(sys.argv[3])
BASE_YRS, MOM_LAG = 3, 2
W_MOM, W_SURGE = 0.70, 0.30     # transparent starting weights (not fitted)


def load_permits():
    P, NAME = {}, {}
    for f in sorted(BPS_DIR.glob("tb3u*.txt")):
        mm = re.search(r"tb3u(\d{4})", f.name)
        if not mm:
            continue
        y = int(mm.group(1))
        for line in f.read_text(errors="replace").splitlines():
            cm = re.search(r"\b(\d{5})\b", line)
            if not cm:
                continue
            rest = line[cm.end():]
            nums = re.findall(r"-?\d[\d,]*", rest)
            if len(nums) >= 6:
                P.setdefault(cm.group(1), {})[y] = int(nums[0].replace(",", ""))
                nm = rest[:rest.find(nums[0])].strip()
                if nm:
                    NAME[cm.group(1)] = nm
    return P, NAME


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


def pct_ranks(vals):   # value -> percentile in [0,1]
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    pr = [0.0]*len(vals)
    for pos, i in enumerate(order):
        pr[i] = pos/(len(vals)-1) if len(vals) > 1 else 0.5
    return pr


def spearman(xs, ys):
    n = len(xs)
    if n < 5:
        return None
    rx, ry = pct_ranks(xs), pct_ranks(ys); mx, my = mean(rx), mean(ry)
    cov = sum((rx[i]-mx)*(ry[i]-my) for i in range(n))
    vx = math.sqrt(sum((v-mx)**2 for v in rx)); vy = math.sqrt(sum((v-my)**2 for v in ry))
    return cov/(vx*vy) if vx and vy else None


def score_year(P, H, NAME, Y):
    """Return list of dicts scoring every eligible metro as of year Y."""
    rows = []
    for cb in set(P) & set(H):
        pm, hp = P[cb], H[cb]
        base = [pm.get(Y-k) for k in range(1, BASE_YRS+1)]
        if any(b is None for b in base) or Y not in pm:
            continue
        bmean = mean(base)
        if bmean <= 0 or Y not in hp or (Y-MOM_LAG) not in hp or hp[Y-MOM_LAG] <= 0:
            continue
        rows.append({"cbsa": cb, "name": NAME.get(cb, cb),
                     "surge": pm[Y]/bmean, "momentum": hp[Y]/hp[Y-MOM_LAG]-1,
                     "fwd": {h: (hp[Y+h]/hp[Y]-1 if (Y+h) in hp and hp[Y] > 0 else None) for h in (1, 2, 3)}})
    if len(rows) < 20:
        return rows
    mp = pct_ranks([r["momentum"] for r in rows]); sp = pct_ranks([r["surge"] for r in rows])
    for i, r in enumerate(rows):
        r["mom_pct"] = round(mp[i], 3); r["surge_pct"] = round(sp[i], 3)
        r["score"] = round(W_MOM*mp[i] + W_SURGE*sp[i], 4)
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows


def main():
    P, NAME = load_permits(); H = load_hpi_annual()
    OUTDIR.mkdir(parents=True, exist_ok=True)

    # 1) Out-of-sample validation: decile spread across as-of years (need +3yr fwd).
    val = []
    for Y in range(2012, 2019):
        rows = [r for r in score_year(P, H, NAME, Y) if r.get("score") is not None and r["fwd"].get(3) is not None]
        if len(rows) < 40:
            continue
        k = max(1, len(rows)//10)
        top = rows[:k]; bot = rows[-k:]
        ic = spearman([r["score"] for r in rows], [r["fwd"][3] for r in rows])
        val.append({"as_of": Y, "n": len(rows),
                    "top_decile_fwd3yr": round(mean(r["fwd"][3] for r in top), 4),
                    "bottom_decile_fwd3yr": round(mean(r["fwd"][3] for r in bot), 4),
                    "long_short_spread": round(mean(r["fwd"][3] for r in top)-mean(r["fwd"][3] for r in bot), 4),
                    "score_rankIC_vs_fwd3yr": round(ic, 3) if ic is not None else None})

    # 2) The demo ranking: as of 2018 (latest scoreable), with realized 2018->2021.
    latest = [r for r in score_year(P, H, NAME, 2018) if r.get("score") is not None]
    for r in latest:
        r["realized_fwd3yr_2018_2021"] = r["fwd"].get(3)

    summary = {
        "model": "BuildSignals Appreciation Model v0.1 (metro, cross-sectional)",
        "components": {"price_momentum_weight": W_MOM, "permit_surge_weight": W_SURGE,
                       "note": "transparent fixed weights, not fitted to outcome"},
        "validation_out_of_sample": val,
        "validation_mean_long_short_spread": round(mean(v["long_short_spread"] for v in val), 4) if val else None,
        "validation_mean_rankIC": round(mean(v["score_rankIC_vs_fwd3yr"] for v in val if v["score_rankIC_vs_fwd3yr"] is not None), 3) if val else None,
        "as_of_demo_year": 2018, "n_metros_scored_2018": len(latest),
    }
    (OUTDIR/"model-summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    # full ranked CSV
    with (OUTDIR/"ranking_2018.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["rank", "cbsa", "metro", "score", "mom_pct", "surge_pct",
                                       "momentum_2yr", "permit_surge", "realized_fwd3yr_2018_2021"])
        for i, r in enumerate(latest, 1):
            w.writerow([i, r["cbsa"], r["name"], r["score"], r["mom_pct"], r["surge_pct"],
                        round(r["momentum"], 4), round(r["surge"], 3),
                        round(r["realized_fwd3yr_2018_2021"], 4) if r["realized_fwd3yr_2018_2021"] is not None else ""])

    print(json.dumps(summary, indent=2))
    print("\nTOP 12 as of 2018 (score | mom% | surge% | realized 2018->2021):")
    for r in latest[:12]:
        rv = r["realized_fwd3yr_2018_2021"]
        print(f"  {r['name'][:34]:34} {r['score']:.3f} | {r['mom_pct']:.2f} | {r['surge_pct']:.2f} | {('%+.1f%%'%(100*rv)) if rv is not None else 'na':>7}")
    print("BOTTOM 6 as of 2018:")
    for r in latest[-6:]:
        rv = r["realized_fwd3yr_2018_2021"]
        print(f"  {r['name'][:34]:34} {r['score']:.3f} | {r['mom_pct']:.2f} | {r['surge_pct']:.2f} | {('%+.1f%%'%(100*rv)) if rv is not None else 'na':>7}")


if __name__ == "__main__":
    main()
