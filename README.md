# Market Research Analytics Pipeline

**A reusable Python framework for collecting, validating, integrating, and analyzing U.S. metropolitan market data from public sources.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)

This independently developed reference implementation demonstrates public API ingestion, five-digit CBSA code normalization, structured transformations, missing-data handling, metadata, quality reporting, descriptive statistics, and reproducible CSV/chart exports.

> **Data provenance:** `examples/demo_output/` contains **synthetic** data. `examples/live_output/` contains a separately labeled **real-data example** retrieved from the U.S. Census ACS 2024 five-year API. This repository does not contain results, specifications, or deliverables from any class or client project. It is a general-purpose exploratory tool, not an investment recommendation engine.

## Quick start: zero credentials

1. Open [`notebooks/market_research_pipeline.ipynb`](notebooks/market_research_pipeline.ipynb) in Google Colab and run the cells in order. The default configuration uses `MODE = "demo"` and does **not** require an API key or a file upload.
2. Or run locally:

   ```bash
   python -m pip install -r requirements.txt
   python market_pipeline.py --mode demo --output-dir outputs
   ```

Example synthetic results are committed under [`examples/demo_output/`](examples/demo_output/). They are for testing the software, **not** evidence about actual metropolitan areas.

## Live Census mode

The U.S. Census Bureau requires a free API key for all queries (effective May 2026).

1. Request a key: https://api.census.gov/data/key_signup.html
2. In Colab, store it under **Secrets** as `CENSUS_API_KEY` and allow notebook access. Do **not** paste credentials into source code.
3. Set `MODE = "live"` and select your `MARKETS` and `INDICATORS`. Run the notebook.

For command-line use, set an environment variable (example uses Bash):

```bash
export CENSUS_API_KEY='YOUR_KEY_HERE'   # never commit this value
python market_pipeline.py --mode live --year 2024 --markets 12420,19740,33460
```

The pipeline requests ACS **five-year estimates** for the specified vintage. The default is **2024**. Census geographic level 310 provides a CBSA identifier for metro and micro areas; the pipeline retrieves the geography table and filters by the chosen five-digit codes. When choosing cities, use the applicable CBSA codes rather than city names.

The live Census request has explicit connection/read timeouts, a small retry budget, schema checks, code matching, and helpful errors when requested markets are absent.

## What it does

```text
User configuration
  ├── Demo source (embedded, explicitly synthetic)
  └── Census ACS 5-year API (authenticated, public data)
       ↓
  Normalize CBSAs / parse numeric estimates
       ↓
  Handle suppressed or missing fields
       ↓
  Calculate transparent indicators
       ↓
  Produce quality flags, metadata, summary statistics
       ↓
  Write CSVs + descriptive chart + run manifest
       ↓
  [Optional] Integrate BLS OEWS occupations from public archive
```

**Available core indicators (select any subset):**

| Output | Source | Meaning |
|---|---|---|
| `population` | ACS B01003_001E | Estimated population |
| `median_household_income_usd` | ACS B19013_001E | Median household income |
| `median_owner_occupied_home_value_usd` | ACS B25077_001E | Median owner-occupied home value |
| `median_monthly_gross_rent_usd` | ACS B25064_001E | Median gross rent |
| `housing_vacancy_rate_pct` | ACS B25002_003E / B25002_001E | Vacant / total housing units (not rental vacancy) |
| `acs_unemployment_rate_pct` | ACS B23025_005E / B23025_003E | Unemployed / civilian labor force (not BLS LAUS) |

**Available configuration:** `MODE`, `MARKETS`, `ACS_YEAR`, `INDICATORS`, `OUTPUT_DIR`, and optional `BLS_ZIP_PATH`. The CLI also accepts `--config examples/config.example.json` and explicit `--markets` / `--indicators` overrides. For a runnable JSON example, see [`examples/config.example.json`](examples/config.example.json). The notebook uses equivalent Python variables so that it is self-contained when opened directly in Colab.

## Optional BLS occupation analysis

The public [BLS OEWS metropolitan data](https://www.bls.gov/oes/tables.htm) supplies estimated jobs by occupation group. Some environments block direct automated downloads from BLS. Therefore this is **optional** and intentionally uses a locally supplied public archive, not a network download that could stall the core pipeline.

1. Download `oesm25ma.zip` from the BLS May 2025 OEWS tables page.
2. Upload it to the Colab Files sidebar or provide a path on the command line.
3. In Colab, set `BLS_ZIP_PATH = "/content/oesm25ma.zip"` and rerun the export cell; on command line use `--bls-zip path/to/oesm25ma.zip`.
4. The code extracts `MSA_M2025_dl.xlsx` (not the nonmetropolitan `BOS_` workbook) and produces `occupational_mix.csv` with shares of estimated employment. Suppressed values remain missing.

This module is for **occupational composition**, not predicting unemployment or future job displacement. BLS OEWS workplace employment and ACS employment measures have different universes and must not be equated.

## Output contract

Every successful run writes:

- `market_indicators.csv` — one row per selected market, one column per selected indicator.
- `quality_report.csv` — a status for each market–indicator combination.
- `data_dictionary.csv` — definitions, units, source variables and source vintage.
- `summary_statistics.csv` — descriptive distributions across selected markets.
- `market_comparison.png` — illustrative market chart, **not** a recommendation ranking.
- `run_manifest.json` — processing mode, source vintage, geography, configuration, synthetic-data flag, and status counts.
- `occupational_mix.csv` — only if the optional BLS ZIP was supplied.

### Example outputs

The [`examples/demo_output`](examples/demo_output) folder contains one successful no-key run. All numbers there are **synthetically constructed** to demonstrate output shape. In live mode, actual ACS estimates replace them.

### Validated live-data example (2024 ACS 5-year estimates)

[`examples/live_output/`](examples/live_output/) contains a reproducible reference run for **Austin (CBSA 12420), Denver (19740), and Minneapolis–St. Paul (33460)**. The files were generated **2026-11-16 UTC** from the [2024 ACS five-year API](https://api.census.gov/data/2024/acs/acs5), not from synthetic example values.

| Metropolitan area | Population | Median household income | Median owner-occupied home value | Median monthly gross rent | Housing vacancy | ACS unemployment |
|---|---:|---:|---:|---:|---:|---:|
| Austin, TX | 2,426,592 | $100,431 | $465,000 | $1,726 | 5.12% | 4.33% |
| Denver, CO | 3,002,721 | $105,762 | $603,800 | $1,874 | 5.30% | 4.46% |
| Minneapolis–St. Paul, MN-WI | 3,713,668 | $99,833 | $374,000 | $1,440 | 4.78% | 4.07% |

![Median household income comparison from the live Census example](examples/live_output/market_comparison.png)

**Verification:** The interactive live run processed 3 markets × 6 indicators, with **18/18 `OK`** quality statuses; a separate direct Census API request matched all 18 exported values; and the four required output files were present. The archive includes the full six-file export, including `run_manifest.json` and `data_dictionary.csv`. These validations confirm consistency with the accessed Census API, not independent accuracy of survey estimates. They are **not part of automated CI**.

**Interpretation:** These are 2024 ACS five-year estimates (a multiyear period), **not** current 2026 observations. Housing vacancy is total vacant housing units divided by total housing units, not rental vacancy; ACS unemployment is not the BLS LAUS series. ACS sampling margins of error are not yet integrated, and the results do not establish investment attractiveness or predict market performance. Reproduce using `MODE = "live"`, `ACS_YEAR = 2024`, the CBSAs above, and your own Census API key.

## Data quality and analytical limitations

- Validate codes rather than silently matching places by ambiguous names. CBSAs are stored as five-character strings.
- Census negative sentinel estimates and suppressed values are converted to missing, **not zero**.
- Percentage indicators have explicit denominators, are bounded between 0 and 100, and retain quality flags when unavailable.
- Results from different source years and geographic vintages should not be combined without a documented crosswalk. This first release intentionally uses **one ACS vintage** and does not claim longitudinal comparability.
- ACS five-year estimates have sampling uncertainty; **this project does not yet compute margins of error**. That is the highest-value statistical extension.
- ACS unemployment and BLS LAUS unemployment are not identical series. Housing vacancy is not rental vacancy, and ACS median housing values are not transaction prices.
- No scoring or prediction is performed. Selecting markets based on these metrics requires industry-specific objectives, additional evidence, and sensitivity analysis.
- The BLS occupation add-on has suppressed records and a workplace-population denominator; neither should be interpreted as individual households.

## Tests and verification

Run automated tests:

```bash
python -m unittest discover -s tests -v
```

The project is tested in no-key demo mode and with a **mocked Census API response**. A live remote call is **not** part of CI because it requires user credentials and network access. A separate interactive live-data run was performed and checked against a second direct request to the 2024 Census ACS API, as documented above. Future changes still require independent live verification.

## Files

```text
market-research-analytics-pipeline/
├── market_pipeline.py             # Self-contained module and command line
├── notebooks/
│   └── market_research_pipeline.ipynb  # Colab-first, standalone notebook
├── examples/
│   ├── config.example.json
│   ├── demo_output/              # Explicitly synthetic results
│   └── live_output/              # Actual ACS 2024 reference results
├── tests/
│   └── test_pipeline.py
├── requirements.txt
├── .gitignore
├── .env.example
├── LICENSE
└── README.md
```

## Sources and usage

- [U.S. Census ACS 2024 5-year API](https://api.census.gov/data/2024/acs/acs5.html) and [geography examples](https://api.census.gov/data/2024/acs/acs5/examples.html)
- [Census API key signup](https://api.census.gov/data/key_signup.html)
- [BLS OEWS tables, May 2025](https://www.bls.gov/oes/tables.htm) and [documentation](https://www.bls.gov/oes/oes_doc.htm)

Publicly accessible source material is not automatically licensed for redistribution. Do not commit downloaded raw BLS or Census datasets unless you have checked their terms. The repository includes synthetic examples instead of redistributed third-party source files. Keep credentials, private data, and institution-specific materials out of source control.

## Suggested extensions

1. ACS margins of error and confidence-aware comparisons.
2. User-supplied, provenance-tracked CBSA boundary crosswalks for historical analysis.
3. Optional modules for other documented public-data providers.
4. Configurable report templates for particular industries, without changing the generic ingestion layer.
