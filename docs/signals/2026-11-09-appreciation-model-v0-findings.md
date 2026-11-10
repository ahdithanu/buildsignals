# Appreciation model v0 — findings

Date: November 9, 2026. **Offline research on free public data. Nothing validated
for production; no source activation, paid calls, or deployment.** Companion to the
signal stack (`2026-11-09-appreciation-signal-stack.md`). Code and results:
`research/appreciation/`.

## Question
Do permit-filing signals predict real estate appreciation, and is a shippable metro
"wedge" model justified? This is the empirical pass behind the strategy that the
model (not the public data) is the product, and that the moat is the frontier/local
layer.

## Data
- Outcome: FHFA House Price Index (all-transactions, MSA, quarterly, 1985-2026).
- Permit signal: Census Building Permits Survey, metro annual units, 2004-2018.
- Join key: CBSA code (FHFA `place_id` == Census CBSA). Both free/public.

## Findings

### 1. The permit signal is real and independent (cross-metro, 342 metros)
Within-year cross-sectional rank-IC of permit surge vs forward appreciation ~0.39,
positive in 7/7 years at 1/2/3yr horizons. Momentum (trailing price appreciation) is
stronger (~0.6). **Controlling for momentum, permit surge keeps ~0.22 (7/7 years)** —
over half its signal is independent of the free price trend. Permit-momentum
correlation is only ~0.34. So permits add information a price feed does not contain.

### 2. Single-metro vs cross-sectional reconciliation (Bend)
In the Bend time-series, momentum reverses at 3yr (buy-after-run-up mean-reverts),
while the permit signal stays positive at every horizon. Across metros, momentum
does **not** reverse (hot metros stay hot vs cold ones). Two different effects: when
to buy *a* metro (time-series, mean-reverting) vs which metro to pick (cross-section,
persistent). Both real; do not conflate.

### 3. Big-project (5+ unit) permitting adds nothing at metro scale
Aggregate 5+ unit surge: raw IC ~0.15, but controlling momentum **and** total permits
it goes slightly negative (0/7 years). At metro aggregate, big multifamily is mostly
supply. The SF-Safeway-style large-approval signal is real but lives at
parcel/neighborhood resolution — invisible to open metro data. Wrong resolution, not
a dead idea; it belongs to the frontier tier.

### 4. The model (v0.2) — momentum + permit surge
Score = 0.70*momentum_pct + 0.30*permit_surge_pct (transparent, not fitted).
Out-of-sample (rank as of a past year, read realized forward 3yr appreciation):

| era | as-of | mean decile spread | mean rank-IC |
|---|---|---|---|
| through 2008 crash | 2007-2009 | +18.5% | 0.54 |
| bottom / early recovery | 2010-2012 | +0.5% | 0.17 |
| recovery | 2013-2018 | +19.3% | 0.70 |

Top 2018 picks and realized 2018-2021: Boise +62%, Coeur d'Alene +58%, Pueblo +41%,
Homosassa Springs +38%, Carson City +34%, Port St. Lucie +34%. It front-ran the boom.

### 5. Downturn stress test
Held up through the crash — positive +18-22% long-short spread in 2007-2009, because
2yr momentum had already de-ranked the deflating bubble metros; its top picks were
energy/rebuild boom towns (Midland, Odessa, Gulfport), not Phoenix/Vegas. But: it is
**not downside protection** (top-decile metros still lost 4-6% in the absolute crash),
and it is **pro-cyclical at turns** — it inverted at the 2011 recovery bottom (IC 0.05).

### 6. The 2011 turn is unpredictable, not undertuned
Two regime overlays tested. A national-gated mean-reversion term mistimed and
degraded 2014-15; a local-trough term was marginal. **Neither fixed 2011** — at the
turn, the rebound metros still looked bad by every backward signal (0 qualified). You
cannot see the bottom from the bottom without lookahead. We refused to tune to one
failure year.

### 7. v0.2 = honest confidence flag, not an overlay
LOW confidence when national HPI is >3% below its prior peak AND national 2-year
growth < 5%. It catches both failure years (2011-12) with no false negatives, but is
coarse (over-warns across the whole post-crash regime) and blind to tops (2007 reads
HIGH going into the crash). That coarseness is honest: in real time 2009/2011/2013
were indistinguishable, so "the post-crash regime is low-confidence" is the most the
data supports.

### 8. Parcel bridge (prototype)
On Bend's 10,500 geolocated filings, a hotspot engine ranks ~1 km sub-areas by
ignition (recent + accelerating permitting), separating downtown infill (high
volume, low acceleration) from frontier edges igniting fast (27th St 5.5x, Stevens
Rd 3.8x) — where undeveloped parcels would be pulled. This is the metro -> area ->
WHERE step on real data; mapping a hotspot to actual ranked parcels still needs
parcel boundaries + assessed land values. Code: `research/appreciation/scripts/
parcel_bridge.py`; a self-contained Bend ignition map is in `research/appreciation/map/`.

## Verdict
A validated, honestly-bounded metro ranker — good enough to be the enterprise wedge,
not defensible on its own (momentum is free; permits add +0.22). The moat is the
frontier/local layer (anchor/entitlement events, parcel land-value step-ups), which
open metro data cannot see and which requires per-county assembly.

## Not done / next
- Live ranking needs a current permit feed (ours stops 2018) — the ingestion layer.
- Frontier slice: parcel land-value outcomes (`parcel_records.land_value` is empty)
  and local anchor-event feeds, built customer-directed after a design partner.
- Optional: productize v0.2 as a tenant-scoped service (gated; keep UNVALIDATED).
