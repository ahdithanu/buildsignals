"""v0.2 FINAL: v0.1 scoring + a turn-risk CONFIDENCE FLAG (no overfit overlay).

Scoring is unchanged from v0.1 (0.70 momentum% + 0.30 permit-surge%). We add a
regime confidence label computed from the national HPI, using only data up to the
as-of year:

  LOW confidence (turn risk) when: national is below its prior peak by >3% AND
  national 2-year growth < 5% (a drawdown without an established recovery -- the
  falling-knife / uncertain-bottom zone where cross-sectional ranking breaks).
  HIGH confidence otherwise.

Honest claim for the flag: it should light up on the years the model actually
failed (2011-2012, IC ~0.05) and stay off on the strong years. We validate that
directly below. This replaces a tuned reversion term we rejected as overfit.
Read-only; run python -I.
"""
from __future__ import annotations
import csv, math, re, sys
from pathlib import Path
from statistics import mean

BPS_DIR = Path(sys.argv[1]); HPI = Path(sys.argv[2])
BASE_YRS, MOM_LAG, W_MOM, W_SURGE = 3, 2, 0.70, 0.30
DD_THRESH, GROWTH_THRESH = -0.03, 0.05


def norm(s): return re.sub(r"\s+", " ", s.replace("*", "").strip()).lower()


def load_permits():
    coded, name2cbsa, uncoded = {}, {}, {}
    for f in sorted(BPS_DIR.glob("tb3u*.txt")):
        y = int(re.search(r"tb3u(\d{4})", f.name).group(1))
        for line in f.read_text(errors="replace").splitlines():
            cm = re.search(r"\b(\d{5})\b", line)
            if cm:
                rest = line[cm.end():]; nums = re.findall(r"-?\d[\d,]*", rest)
                if len(nums) >= 6:
                    cb = cm.group(1); coded.setdefault(cb, {})[y] = int(nums[0].replace(",", ""))
                    nm = norm(rest[:rest.find(nums[0])])
                    if y == 2009 and nm: name2cbsa[nm] = cb
            else:
                nums = re.findall(r"-?\d[\d,]*", line)
                if len(nums) >= 6 and re.match(r"^[A-Za-z]", line.strip()):
                    nm = norm(line[:line.find(nums[0])])
                    if nm: uncoded.setdefault(y, {})[nm] = int(nums[0].replace(",", ""))
    for y, d in uncoded.items():
        for nm, tot in d.items():
            if name2cbsa.get(nm): coded.setdefault(name2cbsa[nm], {})[y] = tot
    return coded


def load_hpi():
    mq, natq, src = {}, {}, "FHFA USA"
    with HPI.open(newline="") as fh:
        for r in csv.DictReader(fh):
            if r["hpi_flavor"] != "all-transactions" or r["frequency"] != "quarterly":
                continue
            try:
                yr, v = int(r["yr"]), float(r["index_nsa"])
            except (ValueError, KeyError):
                continue
            if r["level"] == "MSA":
                mq.setdefault(r["place_id"], {}).setdefault(yr, []).append(v)
            elif r["level"] in ("USA", "USA or Census Division") or r["place_name"].strip().lower().startswith("united states"):
                natq.setdefault(yr, []).append(v)
    metro = {pid: {y: mean(vs) for y, vs in d.items() if vs} for pid, d in mq.items()}
    nat = {y: mean(vs) for y, vs in natq.items() if vs}
    if len(nat) < 10:
        agg = {}
        for d in metro.values():
            for y, v in d.items():
                agg.setdefault(y, []).append(v)
        nat = {y: mean(vs) for y, vs in agg.items()}; src = "cross-metro mean (FHFA USA rows absent)"
    return metro, nat, src


def pr(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i]); out = [0.0]*len(vals)
    for pos, i in enumerate(order):
        out[i] = pos/(len(vals)-1) if len(vals) > 1 else .5
    return out


def spear(xs, ys):
    n = len(xs)
    if n < 5: return None
    rx, ry = pr(xs), pr(ys); mx, my = mean(rx), mean(ry)
    cov = sum((rx[i]-mx)*(ry[i]-my) for i in range(n))
    vx = math.sqrt(sum((v-mx)**2 for v in rx)); vy = math.sqrt(sum((v-my)**2 for v in ry))
    return cov/(vx*vy) if vx and vy else None


def main():
    P = load_permits(); M, NAT, src = load_hpi()
    print(f"national HPI source: {src}\n")

    def confidence(Y):
        if Y not in NAT: return "n/a"
        dd = NAT[Y]/max(v for y, v in NAT.items() if y <= Y) - 1
        g2 = NAT[Y]/NAT[Y-2]-1 if (Y-2) in NAT else 0.0
        return "LOW" if (dd < DD_THRESH and g2 < GROWTH_THRESH) else "HIGH"

    print("FLAG VALIDATION -- does LOW-confidence land on the years the model failed?")
    print(f"{'as-of':>5} {'confidence':>11} {'realized spread':>16} {'realized IC':>12}")
    hi_ic, lo_ic = [], []
    for Y in range(2007, 2016):
        rows = []
        for cb in set(P) & set(M):
            pm, hp = P[cb], M[cb]
            base = [pm.get(Y-k) for k in range(1, BASE_YRS+1)]
            if any(b is None for b in base) or Y not in pm:
                continue
            bm = mean(base)
            if bm <= 0 or Y not in hp or (Y-MOM_LAG) not in hp or hp[Y-MOM_LAG] <= 0 or (Y+3) not in hp or hp[Y] <= 0:
                continue
            rows.append({"s": pm[Y]/bm, "m": hp[Y]/hp[Y-MOM_LAG]-1, "fwd": hp[Y+3]/hp[Y]-1})
        if len(rows) < 40:
            continue
        mp, spp = pr([r["m"] for r in rows]), pr([r["s"] for r in rows])
        for i, r in enumerate(rows):
            r["sc"] = W_MOM*mp[i]+W_SURGE*spp[i]
        rs = sorted(rows, key=lambda r: r["sc"], reverse=True); k = max(1, len(rs)//10)
        sp = mean(x["fwd"] for x in rs[:k]) - mean(x["fwd"] for x in rs[-k:])
        ic = spear([r["sc"] for r in rows], [r["fwd"] for r in rows])
        conf = confidence(Y)
        (lo_ic if conf == "LOW" else hi_ic).append(ic)
        print(f"{Y:>5} {conf:>11} {100*sp:>15.1f}% {ic:>12.2f}")
    print(f"\nmean realized IC  HIGH-confidence years: {mean(hi_ic):.2f} ({len(hi_ic)} yrs)")
    print(f"mean realized IC  LOW-confidence years:  {mean(lo_ic):.2f} ({len(lo_ic)} yrs)")
    print(f"\ncurrent demo ranking (as-of 2018) confidence: {confidence(2018)}")


if __name__ == "__main__":
    main()
