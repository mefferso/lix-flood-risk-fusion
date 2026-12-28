# LIX Flood Risk Fusion

Experimental forecast rainfall/flash flood guidance comparison for southeast Louisiana and southern Mississippi. **Not an operational warning product or calibrated probability of flash flooding.**

## Live inputs

- NOAA REFS 6-hour localized probability matched mean (LPMM) QPF from the native `lpmm` product, retrieved directly from NOAA via [WxAnalysis](https://github.com/mefferso/WxAnalysis) pinned to the independently audited Phase 5.5 baseline `d443406b78dc058b7be5e0b32c247be1be1b2f80`. LPMM is **not** an ensemble maximum, a local percentile, or an exceedance probability. It replaced the retired HREF max product; the resulting amounts are not directly comparable. No fallback to HREF, point/neighborhood probabilities, or a different statistic.
- Native WPC 5-km GRIB2 6-hour FFG from `https://ftp-wpc.ncep.noaa.gov/workoff/ffg/`. Verify `ffldg`, `0-6`, reference time and units. No substitution of one-hour guidance. The existing native source is preserved; the map and fusion now use the six-hour message. Missing native FFG points remain missing in nearest-neighbor resampling. Guidance is a snapshot, not a prediction of future FFG; antecedent rainfall may change it during the forecast.
- Local flood-prone polygons, unchanged. Coverage is **not** all of the CWA or every flood-prone area.

## Method

Four consecutive six-hour UTC windows begin at the most recent three-hour UTC boundary. Use the freshest complete REFS cycle (up to four eligible six-hour cycles; at most 18 hours old), with exact GRIB accumulation start/end, parameter, statistic, units, source identity, scheduled encoded member count and QC verified via WxAnalysis. The native ~3-km QPF is mapped to a ~3-km regular geographic display grid by nearest neighbor; no smoothing, and missing cells remain missing. WPC FFG is sampled at approximately native spacing. At overlapping FFG cell boundaries the minimum positive exact-duration FFG is used. Only collocated cells with valid input and local flood-prone polygons are evaluated; highlight ratio ≥0.75 when QPF ≥0.25 in, with subcategories ≥1 and ≥1.5. The local polygon layer is an extra susceptibility filter, not a validation of the risk thresholds. Ratio cells below 0.75 are not rendered. Quantitative evidence is in per-period metadata, including matched/eligible cell counts and source URLs. A clean map only indicates no qualifying cells **within the evaluated coverage**, not absence of risk. The encoded ensemble count is not a per-pixel contributor count.

The pipeline publishes an explicit unavailable manifest and clears old comparison artifacts on retrieval, QC, coverage or rendering failure; the browser independently rejects obsolete schemas, expired forecast periods, model cycles older than 18 hours, FFG older than 12 hours, and manifest/artifact mismatches. FFG is independently visible when valid. The browser rechecks expiration every minute; refresh to load a newly published cycle. Even a successful scheduled build is not evidence of guidance availability.

## Local verification

Python 3.12:

```sh
pip install -r requirements.txt pytest 'git+https://github.com/mefferso/WxAnalysis.git@d443406b78dc058b7be5e0b32c247be1be1b2f80'
python -m pytest -q
node tests/test_freshness.cjs
python scripts/build_native_lmrfc_ffg.py --duration 6
python scripts/build_refs_risk.py
cp data/ffg/ffg.geojson docs/data/ffg.geojson
cp data/flood_prone/flood_prone.geojson docs/data/flood_prone.geojson
python -m http.server 8000 --directory docs
```

Legacy HREF/FFG scripts and archived files remain for historical reference only; they are not part of the active workflow. REFS LPMM should be complemented by separately interpreted fixed-threshold probabilities and observations in actual heavy rainfall investigations; do not treat the ratio as a probability or use it alone in watch/warning decisions.
