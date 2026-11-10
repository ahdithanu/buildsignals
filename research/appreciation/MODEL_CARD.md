# BuildSignals Appreciation Model v0.2 — model card

Date: November 9, 2026. **Prototype, validated-direction, not production.** Trained
and tested on free public data (FHFA HPI + Census Building Permits). Validation now
spans 2007-2021 forward windows (includes the 2008 crash). v0.2 adds a turn-risk
confidence flag; the scoring is unchanged from v0.1.

## What it is
A cross-sectional metro ranking of expected forward home-price appreciation, plus a
per-period confidence label. The wedge product surface — deliberately on commodity
data so it is cheap and credible; the moat (frontier/local signals) is a separate,
later layer (see below).

## Signals (both validated in step-1 analysis)
- **Price momentum** — trailing 2yr HPI appreciation. Cross-sectional rank-IC ~0.6.
  Strong base, and free.
- **Total permit surge** — metro permit units[t] / mean(units[t-3..t-1]). Rank-IC
  ~0.39, of which **~0.22 is independent of momentum** (positive 7/7 years). The
  piece a price feed does not contain.

Score = 0.70 * momentum_percentile + 0.30 * permit_surge_percentile. **Transparent
fixed weights, not fitted.** Every ranked row exposes both component percentiles.

## Dropped after testing (kept the model honest, not bigger)
- **Aggregate 5+ unit (big multifamily):** no value beyond total permits at metro
  scale (slightly negative, 0/7 yrs). The SF-Safeway-style big-approval signal is
  real but lives at parcel/neighborhood resolution — invisible here.
- **Regime mean-reversion overlay:** rejected. A national-gated version mistimed and
  degraded the strong recovery years; a local-trough version was only marginal.
  Neither fixed the 2011 turn — because that turn is **unpredictable from
  backward-looking data** (at the bottom, the rebound metros still looked bad; 0
  qualified). We refused to tune an overlay to one failure year.

## v0.2 addition: turn-risk confidence flag
Scoring unchanged; we label each period's reliability from the national HPI, using
only data up to the as-of year:
> **LOW confidence** when national HPI is >3% below its prior peak AND national
> 2-year growth < 5% (a drawdown without an established recovery). **HIGH** otherwise.

### Flag validation (does LOW land on the years the model failed?)
| as-of | flag | realized IC | note |
|---|---|---|---|
| 2007 | HIGH | 0.26 | blind spot — peak, just before the crash |
| 2008 | LOW | 0.60 | over-warn (strong year) |
| 2009 | LOW | 0.75 | over-warn |
| 2010 | LOW | 0.40 | |
| **2011** | **LOW** | **0.05** | caught the failure |
| **2012** | **LOW** | **0.05** | caught the failure |
| 2013 | LOW | 0.66 | over-warn |
| 2014 | HIGH | 0.72 | |
| 2015 | HIGH | 0.77 | |

Mean realized IC: HIGH years 0.58, LOW years 0.42. The flag catches **both** genuine
failure years with no false negatives, but it is **coarse** (over-warns across the
whole post-crash regime) and **blind to market tops** (2007 reads HIGH). That
coarseness is honest: in real time 2009/2011/2013 were indistinguishable, so the
only truthful signal is "the whole post-crash drawdown regime is low-confidence."

## Validation (out-of-sample; scoring)
Ranks as of a past year, reads realized forward 3yr appreciation.

| era | as-of years | mean long-short decile spread | mean rank-IC |
|---|---|---|---|
| through the 2008 crash | 2007-2009 | +18.5% | 0.54 |
| bottom / early recovery (flagged LOW) | 2010-2012 | +0.5% | 0.17 |
| recovery | 2013-2018 | +19.3% | 0.70 |

2018 top picks and realized 2018->2021: Boise +62%, Coeur d'Alene +58%, Pueblo +41%,
Homosassa Springs +38%, Carson City +34%, Port St. Lucie +34%. 2018 ranking confidence: HIGH.

## Honest limitations
- **Pro-cyclical at turns.** Weakest at inflections (2010-2012); the flag warns here
  but cannot rank well through them. Not a market-timing or hedging tool.
- **Not downside protection.** In the absolute 2008 crash even top-decile metros lost
  4-6% over 3yr; the model ranks *relative* winners, it does not say "get out."
- **Flag is coarse and top-blind** (see above).
- **Momentum-led** (0.70) — the part that reverses in busts; the permit tilt adds the
  independent edge but does not dominate.
- **Metro-level commodity data** — the wedge, not the moat.
- **Not live** — permits stop at 2018; a current ranking needs a current permit feed
  (the ingestion layer the product must own). HPI is appraisal-based and lags prices.

## Frontier slice (interface, not built — needs local data)
The moat plugs in at parcel/neighborhood resolution, per target market: local
anchor/entitlement events (e.g. SF Safeway -> 848 units), permit onset on
previously-undeveloped parcels, parcel assessed land-value step-ups (county
assessor; `parcel_records.land_value`, currently empty). Expected to be *more*
independent of momentum than metro permits, so to add more than +0.22 — but they
require the hard per-county assembly that is the actual moat. Build
customer-directed, after a design partner names the geographies.

## Artifacts
`appreciation_model.py` (v0.1 scoring + validation), `v2_final.py` (confidence flag
+ validation), `stress_test.py` (crash-era test), `replicate_metros.py` /
`big_project.py` (signal validation), `model-summary.json`, `ranking_2018.csv`.
