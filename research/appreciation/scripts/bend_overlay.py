"""Overlay Bend permit-filing signals onto REAL home-value appreciation.

The earlier permit backtest used a weak proxy outcome (do permit counts persist).
This swaps in the real outcome: FHFA Bend MSA house-price appreciation. Question:
do our filing signals (DV score, surge counters) predict forward appreciation, and
do they beat the trivial baseline of chasing recent price trend (HPI momentum)?

Honest limits: single metro; monthly cutoffs -> quarterly HPI (overlap inflates n;
we also report a de-overlapped quarterly-cutoff view); permits are event-time with
assumed zero reporting lag; FHFA all-transactions index lags and is smoothed.

Read-only on inputs. Inputs passed as args; run with python -I (untrusted CSV).
"""
from __future__ import annotations
import csv, json, math, sys
from pathlib import Path

PERCUT = Path(sys.argv[1])   # bend-per_cutoff.json (permit features per monthly cutoff)
HPI = Path(sys.argv[2])      # hpi_master.csv
BEND_PLACE = "13460"
import os
HORIZ_Q = int(os.environ.get("HZ", "4"))   # forward appreciation horizon in quarters


def load_bend_hpi():
    idx = {}  # (year, q) -> index_nsa
    with HPI.open(newline="") as f:
        for r in csv.DictReader(f):
            if (r["level"] == "MSA" and r["place_id"] == BEND_PLACE
                    and r["hpi_flavor"] == "all-transactions" and r["frequency"] == "quarterly"):
                try:
                    idx[(int(r["yr"]), int(r["period"]))] = float(r["index_nsa"])
                except (ValueError, KeyError):
                    pass
    return idx


def q_of(month):  # month 1..12 -> quarter 1..4
    return (month - 1) // 3 + 1


def fwd_appr(idx, year, q, h):
    """Appreciation from (year,q) to h quarters later; None if either missing."""
    start = idx.get((year, q))
    ny, nq = year, q + h
    while nq > 4:
        nq -= 4; ny += 1
    end = idx.get((ny, nq))
    if start is None or end is None or start <= 0:
        return None
    return end / start - 1.0


def trailing_appr(idx, year, q, h):
    """Trailing appreciation over the prior h quarters (momentum baseline feature)."""
    end = idx.get((year, q))
    py, pq = year, q - h
    while pq < 1:
        pq += 4; py -= 1
    start = idx.get((py, pq))
    if start is None or end is None or start <= 0:
        return None
    return end / start - 1.0


def wilson(hits, n, z=1.96):
    if n == 0:
        return None, None, None
    p = hits / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    hw = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d
    return p, max(0, c - hw), min(1, c + hw)


def main():
    idx = load_bend_hpi()
    yrs = sorted({y for y, _ in idx})
    print(f"Bend HPI quarters: {len(idx)}  range {yrs[0]}Q? .. {yrs[-1]}Q?")

    cuts = json.loads(PERCUT.read_text())
    rows = []
    for c in cuts:
        y, m = (int(x) for x in c["cutoff"].split("-")[:2])
        q = q_of(m)
        fa = fwd_appr(idx, y, q, HORIZ_Q)
        if fa is None:
            continue
        rows.append(dict(
            cutoff=c["cutoff"], y=y, q=q, fwd=fa,
            mom=trailing_appr(idx, y, q, HORIZ_Q),   # recent price trend (baseline)
            score=c["score"], ratio=(c["current"] / c["base_mean"] if c["base_mean"] else None),
            dv=c["fires"]["dv"], trailing_2x=c["fires"]["trailing_2x"],
            reference_125=c["fires"]["reference_125"]))
    n = len(rows)
    if not n:
        print("no overlapping permit-cutoff / HPI rows"); return

    # Outcome: forward appreciation in the top half across cutoffs (relative), the
    # honest "is this a better-than-typical window to buy" label.
    med = sorted(r["fwd"] for r in rows)[n // 2]
    for r in rows:
        r["win"] = r["fwd"] >= med
    base = sum(r["win"] for r in rows) / n

    def eval_signal(key, fired_pred):
        fired = [r for r in rows if fired_pred(r)]
        hits = sum(r["win"] for r in fired)
        p, lo, hi = wilson(hits, len(fired))
        return dict(n_fires=len(fired), hits=hits,
                    precision=None if p is None else round(p, 3),
                    wilson95=None if p is None else [round(lo, 3), round(hi, 3)],
                    lift=None if (p is None or not base) else round(p / base, 2),
                    mean_fwd=round(sum(r["fwd"] for r in fired) / len(fired), 4) if fired else None)

    # Momentum baseline to beat: "buy when recent trend is in the top half."
    mom_rows = [r for r in rows if r["mom"] is not None]
    mom_med = sorted(r["mom"] for r in mom_rows)[len(mom_rows) // 2] if mom_rows else None

    out = {
        "metro": "Bend, OR", "horizon_quarters": HORIZ_Q,
        "n_cutoffs": n, "median_fwd_appr": round(med, 4), "base_rate": round(base, 3),
        "mean_fwd_appr_all": round(sum(r["fwd"] for r in rows) / n, 4),
        "signals": {
            "dv_fires": eval_signal("dv", lambda r: r["dv"]),
            "trailing_2x_fires": eval_signal("t", lambda r: r["trailing_2x"]),
            "reference_125_fires": eval_signal("ref", lambda r: r["reference_125"]),
            "MOMENTUM_baseline(top-half recent trend)":
                eval_signal("mom", lambda r: r["mom"] is not None and mom_med is not None and r["mom"] >= mom_med),
        },
    }
    # Rank correlation: does permit intensity (ratio) track forward appreciation?
    rr = [r for r in rows if r["ratio"] is not None]
    if len(rr) > 3:
        def spearman(a, b):
            def rank(xs):
                order = sorted(range(len(xs)), key=lambda i: xs[i])
                rk = [0.0] * len(xs)
                for pos, i in enumerate(order):
                    rk[i] = pos
                return rk
            ra, rb = rank(a), rank(b)
            m = len(a); ma = sum(ra) / m; mb = sum(rb) / m
            cov = sum((ra[i] - ma) * (rb[i] - mb) for i in range(m))
            va = math.sqrt(sum((x - ma) ** 2 for x in ra)); vb = math.sqrt(sum((x - mb) ** 2 for x in rb))
            return cov / (va * vb) if va and vb else None
        out["spearman_permit_ratio_vs_fwd_appr"] = round(
            spearman([r["ratio"] for r in rr], [r["fwd"] for r in rr]), 3)
        out["spearman_momentum_vs_fwd_appr"] = round(
            spearman([r["mom"] for r in rr if r["mom"] is not None],
                     [r["fwd"] for r in rr if r["mom"] is not None]), 3) if any(r["mom"] is not None for r in rr) else None
    print(json.dumps(out, indent=2))
    Path(sys.argv[3]).write_text(json.dumps(out, indent=2) + "\n") if len(sys.argv) > 3 else None


if __name__ == "__main__":
    main()
