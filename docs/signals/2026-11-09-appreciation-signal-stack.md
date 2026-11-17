# Appreciation signal stack

Date: November 9, 2026. **Status: hypothesis specification, nothing validated.**
This is the factor model we intend to test, not a result. No signal below has been
shown to predict appreciation on our own data. It is the map we validate in the
Phase B empirical pass. Treat every "predicts / leads" claim as a hypothesis to be
confirmed or killed, not a measured fact.

Supersedes nothing; complements `2026-10-18-development-velocity-v0-design.md`,
which covers only Tier 3 (permit counts) and whose backtest (Bend + Columbus,
event-time) found the permit-velocity signal to be a trend-follower a one-line
counter matches. See the current handoff for backtest receipts.

---

## 1. Two targets, not one

A model for "good investment" must predict two different things, kept separate:

- **Appreciation** — forward change in property value over a horizon (e.g. next
  4-8 quarters). This is what most of the stack below predicts.
- **Investment quality** — forward *total return adjusted for risk*: appreciation
  **plus** net rental yield, minus illiquidity and downside. An area can appreciate
  and still be a poor investment (negative carry, hard to exit). Tier IQ below.

## 2. Two regimes: the same signal means different things

| | Existing / developed | Frontier / undeveloped |
|---|---|---|
| Value driver | macro demand applied to built stock | the **transition** raw land -> entitled lots (step-change, often 5-50x) |
| Price signal | liquid, ~efficient (ZHVI, comps) — everyone sees it | thin/absent — raw land barely priced, **inefficiency = edge** |
| Best signal | permit *velocity* (weak, priced) | anchor events + permit *onset* (strong, unpriced) |
| Outcome data | **free** (ZHVI ZIP/metro) | **hard** (county assessor land_value over time) |
| Moat | low — commodity data | **high — the data is hard to assemble** |

The permit paradox: a permit is a *supply* event. In a built-up market, permit
velocity mostly co-moves with an already-hot market (trend-following, priced). At
the frontier, permit *onset* (0 -> first filings) precedes a value step-change no
price feed is showing. The signal is the same; its value is regime-dependent.

---

## 3. The signal stack, by lead time and defensibility

### Tier 1 — Anchor / smart-money siting  (earliest, highest moat)

Sophisticated firms spending hundreds of millions to *bet* an area will grow.
Revealed-preference demand you can piggyback; causal, not merely correlated; lands
before permits broadly move and long before price feeds. **No clean public dataset
exists — it is assembled from messy sources, and that assembly cost is the moat.**

| Signal | What it signals | Lead | Data source | Status / difficulty |
|---|---|---|---|---|
| Gigafactory / major manufacturing (Tesla, Rivian, fabs) | large jobs multiplier -> housing demand; frontier land re-rate | 1-4 yr | news/press NLP, SEC 8-K/capex, state incentive filings, econ-dev boards, job postings | missing; assembled, noisy |
| Data centers / hyperscale | huge capex + power + land demand | shows in **interconnection queue before public** | utility interconnection queues (**ERCOT connector — gated**), PJM/MISO, local permits (**Loudoun connector — gated**) | pieces gated in repo |
| Fortune 100 facility / HQ relocation | anchor employer | 1-3 yr | news, SEC, incentive filings, job postings | missing; assembled |
| Big-box retail & grocery (Target, Costco, Whole Foods) | revealed demographic bet; rooftop confidence | 1-2 yr | retailer site-selection/press, commercial permits | missing; moderate |
| Homebuilder land acquisition (D.R. Horton, Lennar) | pros buying lots now — most direct "smart money in" | 1-3 yr | deed records, builder earnings calls, lot-option news | missing; hard (deeds per-county) |

Investment nuance: anchor events are high-variance — some announcements cancel,
some overshoot into local speculation. This tier needs verification, dedup,
geocoding and an explicit **confidence score**; it is a probabilistic signal.

### Tier 2 — Infrastructure & entitlement  (land becomes buildable)

| Signal | What it signals | Lead | Data source | Status / difficulty |
|---|---|---|---|---|
| Rezoning / up-zoning | raw land becomes developable | 1-3 yr | planning depts (per-jurisdiction) | missing; per-jurisdiction |
| Utility extension (sewer/water/power) | the hard gate on frontier development | 1-4 yr | utility CIP plans, special-district filings | missing; scattered |
| Road / highway / transit projects | accessibility -> demand | 2-5 yr | DOT TIPs, MPO plans | missing; public but messy |
| Annexation / master-plan growth areas | jurisdiction designates where growth goes | 1-5 yr | city/county planning | missing; per-jurisdiction |

### Tier 3 — Development activity (permits)  — what we partly have

| Signal | What it signals | Regime | Status |
|---|---|---|---|
| Permit **onset** (0 -> first) | frontier value step-change beginning | frontier: **strong** | have (Bend event-time) |
| Permit **velocity** (surge) | market already active | developed: **weak, trend-following** | have; backtest shows no edge over a counter |
| Permit **composition** (commercial / large / type mix) | richer than raw counts | both | have (Bend has permit types; no $) |
| Permit **$ valuation** (construction cost) | magnitude of investment | both | **empty in our data (0%)** |

### Tier 4 — Diffuse macro demand  (slow, largely priced; free data)

| Signal | Direction | Data source |
|---|---|---|
| Job & wage growth | strongest demand driver | BLS QCEW / LAUS (county-metro, monthly) |
| Net in-migration | led the 2020-22 Sunbelt boom | IRS SOI county migration, Census ACS |
| Population / household formation | demand pull | Census ACS |
| Income growth | demand pull | Census ACS, BEA |
| Mortgage rates | **regime switch** (killed appreciation 2022-23) | Freddie Mac PMMS |
| Supply elasticity / land-use regulation | **amplifier** — tight supply turns demand into price | Saiz elasticity, Wharton index |

### Tier IQ — Investment quality  (separate target; appreciation is not enough)

| Signal | What it signals | Data source |
|---|---|---|
| Rent-to-price / cap rate | cash yield; carry | ZHVI vs ZORI (free) |
| Rent growth | forward yield | Zillow ZORI |
| Liquidity (days-on-market, price-cut share) | ease of exit | Redfin / Realtor.com data centers |
| Downside / volatility | drawdown risk (2008, 2022) | historical ZHVI/HPI |

### Cross-cutting

- **Regime conditioning** — the dominant factor flipped between the 2020-21
  migration boom and the 2022-23 rate shock. Models must condition on rate/credit
  regime, not fit one era. (Era splits in the Bend backtest already show base-rate
  drift: ~0.39 in 2001-14 vs ~0.17-0.21 later.)
- **Confidence / verification** — especially Tier 1: cancellations, duplicates,
  geocoding. Keep uncertain matches explicit, per AGENTS.md.

---

## 4. How the tiers combine (design intent, not built)

Not a single blended score. The intent:

1. **Corroboration over strength** — a Tier-1 anchor + Tier-2 entitlement + Tier-3
   permit onset in the same sub-area, within a window, is the high-conviction
   pattern. Any one alone is weak or ambiguous.
2. **Confidence-weighted** — each signal carries a confidence; the output carries
   its evidence and uncertainty, not just a number.
3. **Regime-conditioned** — weighting shifts with the rate/credit environment.
4. **Two outputs** — one for appreciation, one for investment quality.

---

## 5. Honest inventory — have / gated / missing

| | State |
|---|---|
| **Have (local/dev)** | Tier 3 permit counts + types (Bend event-time 2000-2026; Columbus corpus). The *weakest* tier, partially. |
| **Have (free, not ingested)** | Tier 4 macro demand (BLS, Census, Freddie) and Tier IQ rent/price (Zillow, Redfin) — public, just not wired. |
| **Gated in repo (technical_hold, inactive)** | Tier-1 pieces: ERCOT interconnection queue, Loudoun (data-center county). Census BPS. Not live; activation is separately gated. |
| **Missing entirely** | The **value outcome** — parcel `land_value` / assessed value over time (0 rows). All Tier-1 anchor-event assembly. Tier-2 entitlement feeds. |

The punchline: we hold the weakest tier (permits) partially, pieces of the
strongest tier (anchors) sit gated, and the outcome we must train and test
against is entirely absent. The moat and the hardest data are the same thing.

---

## 6. What Phase B tests (sequence; anti-scope-creep)

1. **Cheap first** — validate the Tier-4 factor framework against *developed*-area
   appreciation (free ZHVI + BLS/Census) across Bend + a few metros, out-of-sample.
   If factors do not predict in the easy, data-rich case, the frontier model is
   hopeless — kill early.
2. **Then frontier** — locate one county's historical assessed `land_value` (start
   Deschutes/Bend, where permits already exist) and test whether permit onset +
   Tier-1/2 anchor & infrastructure signals preceded land-value step-ups. The real
   moat test; the real data lift. Scope only after step 1 earns it.

Open questions for Phase B: horizon length; geography grain (metro/ZIP now, parcel
later); how to encode regime; Tier-1 verification/confidence method.
