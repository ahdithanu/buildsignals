"""Downturn stress test: run the v0.1 model with forward windows in the 2007-2011
crash. Pre-2009 BPS files lack CBSA codes, so we bridge 2004-2008 metro names to
codes via the 2009 file (closest vintage, pre-2013 redelineation), then score.

Critical as-of years: 2007 (-> realized 2007-2010) and 2008 (-> 2008-2011). The
honest question: does a momentum-led model rank the eventual biggest LOSERS at the
top going into the crash (pro-cyclical inversion)? Read-only; run python -I.
"""
from __future__ import annotations
import csv, math, re, sys
from pathlib import Path
from statistics import mean

BPS_DIR = Path(sys.argv[1]); HPI = Path(sys.argv[2])
BASE_YRS, MOM_LAG, W_MOM, W_SURGE = 3, 2, 0.70, 0.30


def norm(s):
    return re.sub(r"\s+", " ", s.replace("*", "").strip()).lower()


def load_permits():
    coded = {}       # cbsa -> {year: total}
    name2cbsa = {}   # normname -> cbsa (from 2009 coded file)
    uncoded = {}     # year -> {normname: total}
    for f in sorted(BPS_DIR.glob("tb3u*.txt")):
        y = int(re.search(r"tb3u(\d{4})", f.name).group(1))
        for line in f.read_text(errors="replace").splitlines():
            cm = re.search(r"\b(\d{5})\b", line)
            if cm:   # coded (2009+)
                rest = line[cm.end():]; nums = re.findall(r"-?\d[\d,]*", rest)
                if len(nums) >= 6:
                    cb = cm.group(1); coded.setdefault(cb, {})[y] = int(nums[0].replace(",", ""))
                    nm = norm(rest[:rest.find(nums[0])])
                    if y == 2009 and nm:
                        name2cbsa[nm] = cb
            else:    # uncoded (2004-2008): name then numbers
                mnum = re.search(r"\s(\d[\d,]*)\s", line)
                nums = re.findall(r"-?\d[\d,]*", line)
                if mnum and len(nums) >= 6 and re.match(r"^[A-Za-z]", line.strip()):
                    nm = norm(line[:line.find(nums[0])])
                    if nm:
                        uncoded.setdefault(y, {})[nm] = int(nums[0].replace(",", ""))
    # fold uncoded into coded panel via the 2009 name->cbsa bridge
    matched = miss = 0
    for y, d in uncoded.items():
        for nm, tot in d.items():
            cb = name2cbsa.get(nm)
            if cb:
                coded.setdefault(cb, {})[y] = tot; matched += 1
            else:
                miss += 1
    print(f"bridged pre-2009 rows: matched={matched} unmatched={miss} (map size {len(name2cbsa)})")
    return coded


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


def pr(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i]); out = [0.0]*len(vals)
    for pos, i in enumerate(order):
        out[i] = pos/(len(vals)-1) if len(vals) > 1 else .5
    return out


def spear(xs, ys):
    n = len(xs)
    if n < 5:
        return None
    rx, ry = pr(xs), pr(ys); mx, my = mean(rx), mean(ry)
    cov = sum((rx[i]-mx)*(ry[i]-my) for i in range(n))
    vx = math.sqrt(sum((v-mx)**2 for v in rx)); vy = math.sqrt(sum((v-my)**2 for v in ry))
    return cov/(vx*vy) if vx and vy else None


def main():
    P, H = load_permits(), load_hpi_annual()
    py = sorted({y for d in P.values() for y in d}); print("permit years now:", py[0], "-", py[-1])
    print(f"\n{'as-of':>5} {'n':>4} {'topDecile fwd3yr':>16} {'botDecile':>10} {'L-S spread':>11} {'rankIC':>7}   regime")
    for Y in range(2007, 2016):
        rows = []
        for cb in set(P) & set(H):
            pm, hp = P[cb], H[cb]
            base = [pm.get(Y-k) for k in range(1, BASE_YRS+1)]
            if any(b is None for b in base) or Y not in pm:
                continue
            bm = mean(base)
            if bm <= 0 or Y not in hp or (Y-MOM_LAG) not in hp or hp[Y-MOM_LAG] <= 0 or (Y+3) not in hp or hp[Y] <= 0:
                continue
            rows.append({"cb": cb, "surge": pm[Y]/bm, "mom": hp[Y]/hp[Y-MOM_LAG]-1, "fwd": hp[Y+3]/hp[Y]-1})
        if len(rows) < 40:
            print(f"{Y:>5} {len(rows):>4}  (insufficient)")
            continue
        mp, sp = pr([r["mom"] for r in rows]), pr([r["surge"] for r in rows])
        for i, r in enumerate(rows):
            r["score"] = W_MOM*mp[i] + W_SURGE*sp[i]
        rows.sort(key=lambda r: r["score"], reverse=True)
        k = max(1, len(rows)//10); top, bot = rows[:k], rows[-k:]
        t, b = mean(r["fwd"] for r in top), mean(r["fwd"] for r in bot)
        ic = spear([r["score"] for r in rows], [r["fwd"] for r in rows])
        regime = "CRASH forward" if Y in (2007, 2008) else ("recovery" if Y >= 2012 else "mixed")
        print(f"{Y:>5} {len(rows):>4} {100*t:>14.1f}% {100*b:>9.1f}% {100*(t-b):>10.1f}% {ic:>7.2f}   {regime}")
        if Y == 2007:
            print("   TOP-5 model picks as of 2007 and realized 2007->2010:")
            # need names: recover from coded via any later name? skip name, show cbsa + numbers
            for r in top[:5]:
                print(f"     cbsa {r['cb']}  mom={100*r['mom']:+.0f}% surge={r['surge']:.2f}  -> realized {100*r['fwd']:+.1f}%")


if __name__ == "__main__":
    main()
