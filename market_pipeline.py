"""Independent public-data metropolitan market research pipeline.

No university, client, or academic-project files are required. The demo data
are deliberately SYNTHETIC. Live Census observations require a personal key.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

GEO_FIELD = "metropolitan statistical area/micropolitan statistical area"
CENSUS_BASE = "https://api.census.gov/data"
OEWS_DATA_URL = "https://www.bls.gov/oes/tables.htm"

# Independent demonstration metros (not the academic project's market list).
EXAMPLE_MARKETS = {
    "12420": "Austin–Round Rock–San Marcos, TX",
    "19740": "Denver–Aurora–Centennial, CO",
    "33460": "Minneapolis–St. Paul–Bloomington, MN-WI",
}

ACS_FIELDS = {
    "B01003_001E": "population",
    "B19013_001E": "median_household_income_usd",
    "B25077_001E": "median_owner_occupied_home_value_usd",
    "B25064_001E": "median_monthly_gross_rent_usd",
    "B25002_001E": "housing_units",
    "B25002_003E": "vacant_housing_units",
    "B23025_003E": "civilian_labor_force",
    "B23025_005E": "civilian_unemployed",
}

INDICATOR_INFO = {
    "population": ("people", "ACS B01003_001E", "Estimated population; ACS 5-year"),
    "median_household_income_usd": ("USD", "ACS B19013_001E", "Median household income"),
    "median_owner_occupied_home_value_usd": ("USD", "ACS B25077_001E", "Median owner-occupied housing-unit value"),
    "median_monthly_gross_rent_usd": ("USD/month", "ACS B25064_001E", "Median gross rent; rented units"),
    "housing_vacancy_rate_pct": ("percent", "ACS B25002_003E / B25002_001E", "Vacant / total housing units; NOT rental vacancy rate"),
    "acs_unemployment_rate_pct": ("percent", "ACS B23025_005E / B23025_003E", "Unemployed / civilian labor force; NOT BLS LAUS unemployment"),
}

DEFAULT_INDICATORS = list(INDICATOR_INFO)

# This is synthetic, purpose-built demo input: NOT official observations.
SYNTHETIC_INPUT = [
    {"cbsa": "12420", "NAME": "Synthetic Austin Metro", "population": 2570000,
     "median_household_income_usd": 102000, "median_owner_occupied_home_value_usd": 453000,
     "median_monthly_gross_rent_usd": 1660, "housing_units": 1070000,
     "vacant_housing_units": 81000, "civilian_labor_force": 1420000, "civilian_unemployed": 48280},
    {"cbsa": "19740", "NAME": "Synthetic Denver Metro", "population": 3080000,
     "median_household_income_usd": 108000, "median_owner_occupied_home_value_usd": 582000,
     "median_monthly_gross_rent_usd": 1780, "housing_units": 1310000,
     "vacant_housing_units": 86500, "civilian_labor_force": 1660000, "civilian_unemployed": 54780},
    {"cbsa": "33460", "NAME": "Synthetic Minneapolis Metro", "population": 3750000,
     "median_household_income_usd": 96000, "median_owner_occupied_home_value_usd": 374000,
     "median_monthly_gross_rent_usd": 1330, "housing_units": 1570000,
     "vacant_housing_units": 112000, "civilian_labor_force": 2060000, "civilian_unemployed": 70040},
]


def normalize_cbsa(value: object) -> str:
    """Normalize a CBSA code, preserving leading zeros; reject non-CBSA strings."""
    s = str(value).strip()
    if not re.fullmatch(r"\d{1,5}", s):
        raise ValueError(f"Invalid CBSA code {value!r}; expected 1-5 digits")
    return s.zfill(5)


def validate_markets(markets: dict[str, str]) -> dict[str, str]:
    if not markets:
        raise ValueError("Specify at least one metro CBSA code")
    normalized = {normalize_cbsa(k): str(v).strip() for k, v in markets.items()}
    if len(normalized) != len(markets):
        raise ValueError("Market codes normalize to duplicate CBSAs")
    if any(not v for v in normalized.values()):
        raise ValueError("Every market needs a readable display name")
    return normalized


def get_census_key() -> str | None:
    """Secrets stay out of source files, output, and notebook display."""
    key = os.environ.get("CENSUS_API_KEY", "").strip()
    if key:
        return key
    try:
        from google.colab import userdata  # type: ignore
        return (userdata.get("CENSUS_API_KEY") or "").strip() or None
    except Exception:
        return None


def session_with_retries() -> requests.Session:
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=0.7,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_acs_metros(year: int, markets: dict[str, str], api_key: str,
                     session: requests.Session | None = None) -> pd.DataFrame:
    """Fetch 5-year ACS metro geographies in one API request, then filter."""
    if not (2018 <= int(year) <= 2024):
        raise ValueError("Verified configuration supports ACS 5-year vintages 2018–2024")
    markets = validate_markets(markets)
    if not api_key or not api_key.strip():
        raise ValueError("CENSUS_API_KEY is required in live mode")
    params = {"get": ",".join(["NAME", *ACS_FIELDS.keys()]),
              "for": f"{GEO_FIELD}:*", "key": api_key}
    client = session or session_with_retries()
    try:
        response = client.get(f"{CENSUS_BASE}/{year}/acs/acs5",
                              params=params, timeout=(10, 40))
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        # Never include the request URL: it contains the secret API key.
        raise RuntimeError("Census API request failed. Check connectivity, key permissions, and selected year.") from None
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError("Census response is empty or malformed")
    headers, *rows = payload
    if len(headers) != len(set(headers)) or not all(len(x) == len(headers) for x in rows):
        raise ValueError("Census response has inconsistent fields")
    frame = pd.DataFrame(rows, columns=headers)
    if GEO_FIELD not in frame:
        raise ValueError("Census response did not include the CBSA geographic identifier")
    frame = frame.rename(columns={GEO_FIELD: "cbsa", **ACS_FIELDS})
    frame["cbsa"] = frame["cbsa"].map(normalize_cbsa)
    frame = frame[frame["cbsa"].isin(markets)].copy()
    if frame["cbsa"].duplicated().any():
        raise ValueError("Duplicate Census CBSA records")
    missing = sorted(set(markets) - set(frame["cbsa"]))
    if missing:
        raise ValueError(f"Selected CBSAs missing in ACS {year}: {missing}. Check codes and vintage.")
    frame["market"] = frame["cbsa"].map(markets)
    return frame


def load_demo(markets: dict[str, str]) -> pd.DataFrame:
    """Only example markets are supported in synthetic demo mode."""
    markets = validate_markets(markets)
    frame = pd.DataFrame(SYNTHETIC_INPUT)
    missing = sorted(set(markets) - set(frame["cbsa"]))
    if missing:
        raise ValueError(f"Demo contains only CBSAs {sorted(frame['cbsa'])}; use live mode for {missing}.")
    frame = frame[frame["cbsa"].isin(markets)].copy()
    frame["market"] = frame["cbsa"].map(markets)
    return frame


def transform_acs(raw: pd.DataFrame, indicators: Iterable[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Transform counts to typed estimates and rates; flag invalid/missing data."""
    selected = list(indicators)
    if not selected or len(selected) != len(set(selected)):
        raise ValueError("Choose distinct, nonempty indicators")
    invalid_selected = sorted(set(selected) - set(INDICATOR_INFO))
    if invalid_selected:
        raise ValueError(f"Unknown indicators: {invalid_selected}")
    frame = raw.copy()
    if frame.empty or frame["cbsa"].duplicated().any():
        raise ValueError("Raw input is empty or contains duplicate CBSAs")
    for col in ACS_FIELDS.values():
        if col not in frame:
            raise ValueError(f"Missing required source field {col}")
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
        # Census negative codes indicate suppression, absence, or other non-estimates.
        frame.loc[frame[col] < 0, col] = float("nan")
    rate_specs = {
        "housing_vacancy_rate_pct": ("vacant_housing_units", "housing_units"),
        "acs_unemployment_rate_pct": ("civilian_unemployed", "civilian_labor_force"),
    }
    for name, (numerator, denominator) in rate_specs.items():
        frame[name] = (100 * frame[numerator] / frame[denominator].where(frame[denominator] > 0))
        frame.loc[~frame[name].between(0, 100), name] = float("nan")
    for val, total in [("vacant_housing_units", "housing_units"),
                       ("civilian_unemployed", "civilian_labor_force")]:
        bad = (frame[val].notna() & frame[total].notna() & (frame[val] > frame[total]))
        if bad.any():
            frame.loc[bad, val] = float("nan")
            frame.loc[bad, "housing_vacancy_rate_pct" if val == "vacant_housing_units" else "acs_unemployment_rate_pct"] = float("nan")
    output = frame[["cbsa", "market", *selected]].sort_values("cbsa").reset_index(drop=True)
    long = output.melt(id_vars=["cbsa", "market"], var_name="indicator", value_name="value")
    long["quality_status"] = long["value"].map(lambda v: "MISSING" if pd.isna(v) else "OK")
    quality = long[["cbsa", "market", "indicator", "quality_status"]]
    return output, quality


def indicator_dictionary(indicators: Iterable[str], year: int) -> pd.DataFrame:
    result = []
    for name in indicators:
        units, source, definition = INDICATOR_INFO[name]
        result.append({"indicator": name, "units": units, "source_variable": source,
                       "definition": definition, "data_vintage": year,
                       "geography": "CBSA metro/micropolitan API geography"})
    return pd.DataFrame(result)


def summary_statistics(frame: pd.DataFrame, indicators: list[str]) -> pd.DataFrame:
    result = (frame[indicators].describe().T.reset_index()
              .rename(columns={"index": "indicator"}))
    return result


def load_bls_oews(zip_path: str | Path, markets: dict[str, str]) -> pd.DataFrame:
    """Optional public BLS OEWS May 2025 archive; major occupation employment shares.

    This adapter is independent of the ACS comparison and never silently imputes
    suppressed employment as zero. Zip contains MSA_M2025_dl.xlsx.
    """
    markets = validate_markets(markets)
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if Path(n).name.lower() == "msa_m2025_dl.xlsx"]
        if len(names) != 1:
            raise ValueError("Expected exactly one MSA_M2025_dl.xlsx in OEWS archive")
        raw = pd.read_excel(io.BytesIO(zf.read(names[0])), dtype=str)
    raw.columns = raw.columns.str.strip().str.upper()
    required = {"AREA", "OCC_CODE", "OCC_TITLE", "O_GROUP", "TOT_EMP"}
    if not required.issubset(raw.columns):
        raise ValueError(f"BLS file missing columns: {sorted(required - set(raw.columns))}")
    raw["cbsa"] = raw["AREA"].str.strip().map(normalize_cbsa)
    raw = raw[raw["cbsa"].isin(markets)].copy()
    totals = raw[raw["OCC_CODE"].eq("00-0000")].copy()
    totals["metro_total_jobs"] = pd.to_numeric(totals["TOT_EMP"], errors="coerce")
    totals = totals[["cbsa", "metro_total_jobs"]]
    if totals["cbsa"].duplicated().any():
        raise ValueError("BLS duplicated a metro total")
    groups = raw[raw["O_GROUP"].str.strip().str.lower().eq("major")].copy()
    groups["estimated_jobs"] = pd.to_numeric(groups["TOT_EMP"], errors="coerce")
    groups = groups.merge(totals, on="cbsa", validate="many_to_one")
    groups["employment_share_pct"] = (groups["estimated_jobs"] / groups["metro_total_jobs"] * 100)
    groups["market"] = groups["cbsa"].map(markets)
    return groups[["cbsa", "market", "OCC_CODE", "OCC_TITLE", "estimated_jobs", "metro_total_jobs", "employment_share_pct"]].rename(
        columns={"OCC_CODE": "soc_group", "OCC_TITLE": "occupation_group"}).sort_values(["cbsa", "estimated_jobs"], ascending=[True, False]).reset_index(drop=True)


def create_chart(frame: pd.DataFrame, output_path: Path) -> None:
    """One descriptive comparison; never an inferred market ranking."""
    metric = "median_household_income_usd" if "median_household_income_usd" in frame else frame.columns[2]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    valid = frame[["market", metric]].dropna().sort_values(metric)
    ax.barh(valid["market"], valid[metric])
    ax.set_xlabel(metric.replace("_", " ").title())
    ax.set_title("Metropolitan comparison — descriptive, not a ranking")
    ax.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def execute_pipeline(*, mode: str = "demo", markets: dict[str, str] | None = None,
                     indicators: list[str] | None = None, year: int = 2024,
                     output_dir: str | Path = "outputs", api_key: str | None = None,
                     bls_zip: str | Path | None = None,
                     session: requests.Session | None = None) -> dict[str, object]:
    markets = validate_markets(markets or EXAMPLE_MARKETS)
    indicators = indicators or DEFAULT_INDICATORS
    if mode not in ("demo", "live"):
        raise ValueError("MODE must be 'demo' or 'live'")
    if mode == "live":
        key = api_key if api_key is not None else get_census_key()
        if not key:
            raise ValueError("Live mode requires CENSUS_API_KEY in an environment variable or Colab Secrets")
        raw = fetch_acs_metros(year, markets, key, session=session)
    else:
        raw = load_demo(markets)
    data, qc = transform_acs(raw, indicators)
    descriptions = indicator_dictionary(indicators, year)
    stats = summary_statistics(data, indicators)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    data.to_csv(out / "market_indicators.csv", index=False)
    qc.to_csv(out / "quality_report.csv", index=False)
    descriptions.to_csv(out / "data_dictionary.csv", index=False)
    stats.to_csv(out / "summary_statistics.csv", index=False)
    create_chart(data, out / "market_comparison.png")
    optional_bls = None
    if bls_zip:
        optional_bls = load_bls_oews(bls_zip, markets)
        optional_bls.to_csv(out / "occupational_mix.csv", index=False)
    manifest = {
        "project": "market-research-analytics-pipeline",
        "mode": mode,
        "sample_data_synthetic": mode == "demo",
        "source": "US Census ACS 5-year" if mode == "live" else "Synthetic demonstration records",
        "source_url": f"{CENSUS_BASE}/{year}/acs/acs5" if mode == "live" else None,
        "acs_year": year,
        "geo_level": "CBSA metro/micropolitan API geography",
        "markets": markets,
        "indicators": indicators,
        "utc_generated_at": datetime.now(timezone.utc).isoformat(),
        "warnings": ["The demo values are synthetic, not official estimates"] if mode == "demo" else
                    ["ACS estimates are cross-sectional, not forecasts; review sampling margins of error", "CBSA vintage may differ from other source datasets"],
        "optional_bls_oews": bool(bls_zip),
        "oews_source_url": OEWS_DATA_URL if bls_zip else None,
        "quality_status_counts": qc["quality_status"].value_counts().to_dict(),
        "rows": len(data),
    }
    (out / "run_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"data": data, "quality": qc, "dictionary": descriptions,
            "statistics": stats, "manifest": manifest, "occupational_mix": optional_bls}


def main() -> None:
    parser = argparse.ArgumentParser(description="Configurable metropolitan market research")
    parser.add_argument("--config", default=None, help="Optional JSON configuration path")
    parser.add_argument("--mode", choices=["demo", "live"], default=None)
    parser.add_argument("--year", type=int, default=None)
    parser.add_argument("--markets", default=None, help="Comma-separated CBSA codes")
    parser.add_argument("--indicators", default=None, help="Comma-separated indicator names")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--bls-zip", default=None)
    args = parser.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else {}
    mode = args.mode or cfg.get("mode", "demo")
    year = args.year or cfg.get("acs_year", 2024)
    raw_markets = cfg.get("markets", EXAMPLE_MARKETS)
    if args.markets:
        cbsa_codes = [normalize_cbsa(x) for x in args.markets.split(",")]
        markets = {cbsa: raw_markets.get(cbsa, EXAMPLE_MARKETS.get(cbsa, f"CBSA {cbsa}"))
                   for cbsa in cbsa_codes}
    else:
        markets = raw_markets
    indicators = (args.indicators.split(",") if args.indicators else
                  cfg.get("indicators", DEFAULT_INDICATORS))
    output_dir = args.output_dir or cfg.get("output_dir", "outputs")
    bls_zip = args.bls_zip or cfg.get("bls_zip_path")
    results = execute_pipeline(mode=mode, markets=markets, indicators=indicators,
                               year=year, output_dir=output_dir, bls_zip=bls_zip)
    print(f"Completed {mode} pipeline: {len(results['data'])} markets, "
          f"{len(indicators)} indicators. Files saved to {output_dir}/")


if __name__ == "__main__":
    main()
