# Appreciation model research (v0.2)

**Status: offline research / prototype. NOT production, NOT validated for release.**
Built on free public data to test whether permit-filing signals predict real estate
appreciation and whether a shippable "wedge" model is justified. Nothing here is a
live product path or a source activation. See `MODEL_CARD.md` for the model and its
honest limits, and `docs/signals/2026-11-09-appreciation-model-v0-findings.md` for
the full findings narrative.

## What it answers
1. Do permit signals predict appreciation across metros? (yes — permit surge rank-IC
   ~0.39, of which ~0.22 is **independent** of price momentum, positive 7/7 years)
2. Does a combined momentum + permit model work out-of-sample? (yes — +17-19% decile
   spread, IC ~0.6; front-ran the 2018-2021 boom)
3. Does it survive a downturn? (held up through 2008; pro-cyclical at turns; not
   downside protection)
4. Can the turn-risk be fixed? (no overfit overlay earned its place; added an honest
   confidence flag instead)

## Data (free public; NOT committed — fetch locally)
```sh
mkdir -p data/bps
# FHFA House Price Index (all metros, quarterly; the appreciation outcome)
curl -L https://www.fhfa.gov/hpi/download/monthly/hpi_master.csv -o data/hpi_master.csv
# Census Building Permits Survey, metro annual units (the permit signal), 2004-2018
for y in $(seq 2004 2018); do
  curl -L "https://www.census.gov/construction/bps/txt/tb3u$y.txt" -o "data/bps/tb3u$y.txt"
done
```
Join key = CBSA code (FHFA `place_id` == Census CBSA). Pre-2009 BPS files have no
CBSA column; `stress_test.py`/`v2_final.py` bridge their names via the 2009 file.

## Run (each script is read-only, takes paths as args; use `python -I`)
```sh
python -I scripts/replicate_metros.py data/bps data/hpi_master.csv   # cross-metro signal validation
python -I scripts/big_project.py       data/bps data/hpi_master.csv  # 5+ unit big-project test
python -I scripts/appreciation_model.py data/bps data/hpi_master.csv model_out  # the model + validation
python -I scripts/stress_test.py       data/bps data/hpi_master.csv  # 2008 crash stress test
python -I scripts/v2_final.py          data/bps data/hpi_master.csv  # turn-risk confidence flag
```
`scripts/bend_overlay.py` is cross-workstream: it joins the Bend permit event-time
per-cutoff file from the permit backtest to FHFA Bend HPI. Optional.

## Results (`results/`)
- `ranking_2018.csv` — all 335 metros ranked as of 2018 with components + realized 2018-2021
- `model-summary.json` — out-of-sample validation summary
- `metro-replication-result.json`, `big-project-result.json`, `bend-overlay-*.json`

## Parcel bridge (where-to-look) + map
`scripts/parcel_bridge.py` turns geolocated filings into ranked ignition hotspots —
~1 km grid cells whose permitting is recent and accelerating vs their own past —
separating built-up core (high volume) from frontier edges (high acceleration).
`scripts/export_map.py` writes `map/map_data.json`; `map/index.html` is a
self-contained map (open locally; also published as an artifact). Runs on the local
`dealsignal.db` (Bend has 10,500 geolocated permits):
```sh
python -I scripts/parcel_bridge.py dealsignal.db results/parcel-bridge-bend.json
python -I scripts/export_map.py     dealsignal.db map/map_data.json
```
This is the metro-signal -> hot area -> WHERE-is-igniting step. Turning a hotspot
into a ranked list of actual parcels needs parcel boundaries + assessed land values
(empty) — the moat layer.

## Parcel finder (acquisition candidates near a hotspot)
`scripts/parcel_finder.py` queries REAL parcels near an ignition hotspot from
Deschutes County's public taxlot/assessor GIS (ArcGIS REST) and ranks acquisition
targets. It batch-joins the county's public assessor tables by taxlot:
- **Roll Values** (`TablesFD/3`): `RMV_Land` / `RMV_Impr` / `RMV_Total`. The
  **improvement ratio** `RMV_Impr/RMV_Total` is the vacant/underdeveloped signal -
  ~0 is raw land, ~1 is a built-out lot - and `undeveloped = 1 - ratio` is now the
  lead term in the score, so the ranking favors large, cheap-structure land on the
  frontier edge instead of just big lots.
- **Improvements** (`TablesFD/2`): assessor acreage, `Year_Built`, property class,
  `Total_Sqft` -> a `likely_vacant` flag.
- **Zoning / UGB** (`Summary_Information/0`): `ZONE` + `URBAN_GROWTH_BOUNDARY`.
  Land inside a city UGB (e.g. `UA` urbanizable) is the land that actually converts;
  farm/forest `EFU` land carries entitlement risk and gets a mild score penalty
  (tilt, not a hard filter - EFU lots still appear with their zone shown).
- **Sales** (`TablesFD/9`): last sale price, for hold-time / turnover context.
```sh
python3 scripts/parcel_finder.py   # -> results/parcel-candidates-27thSt.json
```
Top candidate near the 27th St igniting edge: **60901 27TH ST, 28 ac, zone UA
(inside Bend's UGB), 100% undeveloped raw land, ~$0.59M land RMV, 0.46 km out.**

### Listings feed (for-sale + price)
`scripts/listings_feed.py` is a pluggable adapter the finder calls to enrich its
top candidates with live for-sale status and list price. For-sale/price is only
available from a **licensed** feed - there is no free public API and we never
scrape Zillow / Redfin / Realtor (against their terms, bot-blocked). Adapters:
- **RESO Web API** (an MLS board) and **Zillow Bridge Data Output** - the real
  for-sale + list-price sources.
- **ATTOM** property detail - assessed/AVM **value context only**, not MLS
  for-sale status (the adapter says so rather than overclaiming).

Credentials are read **only from environment variables** (`RESO_BASE_URL`/`RESO_TOKEN`,
`BRIDGE_DATASET`/`BRIDGE_TOKEN`, or `ATTOM_API_KEY`) - never hard-coded or logged.
With **no feed configured** every row is marked `no_feed_configured` and the
county-record + search deep-links still carry the human; the finder never
fabricates a for-sale. Only the top `TOP_N_ENRICH` (15) candidates are looked up,
to bound paid-API credits. Adapters follow each provider's documented request
shape but are **unverified against a live key in this repo** - MLS field mappings
vary, so confirm against your own key. Owner names stay TYPE-only in the output.

## Honest bounds
Metro-level only (the wedge, not the moat); one broad era for the panel; FHFA HPI is
appraisal-based and lags true prices; permits stop at 2018 (a live model needs a
current permit feed). The moat is the frontier/local layer (anchor events, parcel
land-value), not built here — see the signal stack in `docs/signals/`.
