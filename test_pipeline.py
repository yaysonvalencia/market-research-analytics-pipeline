"""Dependency-free unittest suite: synthetic demo and mocked public API response."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import market_pipeline as mp


class MarketPipelineTests(unittest.TestCase):
    def test_demo_produces_six_indicators_and_quality_rows(self):
        with tempfile.TemporaryDirectory() as out:
            result = mp.execute_pipeline(output_dir=out, mode="demo")
            self.assertEqual(len(result["data"]), 3)
            self.assertEqual(len(result["quality"]), 18)
            self.assertEqual(set(result["quality"]["quality_status"]), {"OK"})
            self.assertTrue(result["manifest"]["sample_data_synthetic"])
            for name in ["market_indicators.csv", "quality_report.csv", "data_dictionary.csv",
                         "summary_statistics.csv", "market_comparison.png", "run_manifest.json"]:
                self.assertTrue((Path(out) / name).exists(), name)

    def test_invalid_market_codes_rejected(self):
        with self.assertRaises(ValueError):
            mp.validate_markets({"Atlanta": "Invalid"})
        with self.assertRaises(ValueError):
            mp.validate_markets({"12420": "First", "012420": "Second"})

    def test_missing_and_suppressed_estimates_not_zeroed(self):
        frame = mp.load_demo({"12420": "Austin"})
        frame["median_household_income_usd"] = frame["median_household_income_usd"].astype(object)
        frame.loc[:, "median_household_income_usd"] = "-666666666"
        frame.loc[:, "housing_units"] = 0
        data, qc = mp.transform_acs(frame, ["median_household_income_usd", "housing_vacancy_rate_pct"])
        self.assertTrue(pd.isna(data.loc[0, "median_household_income_usd"]))
        self.assertTrue(pd.isna(data.loc[0, "housing_vacancy_rate_pct"]))
        self.assertEqual((qc["quality_status"] == "MISSING").sum(), 2)

    def test_invalid_numerator_excluded(self):
        frame = mp.load_demo({"12420": "Austin"})
        frame.loc[:, "civilian_unemployed"] = 999999999
        output, _ = mp.transform_acs(frame, ["acs_unemployment_rate_pct"])
        self.assertTrue(pd.isna(output.loc[0, "acs_unemployment_rate_pct"]))

    def test_live_api_mock(self):
        markets = {"12420": "Austin", "19740": "Denver"}
        headers = ["NAME", *mp.ACS_FIELDS.keys(), mp.GEO_FIELD]
        row1 = ["Austin TX", "2570000", "100000", "400000", "1500", "1050000", "84000", "1410000", "50000", "12420"]
        row2 = ["Denver CO", "3000000", "110000", "570000", "1800", "1300000", "95000", "1600000", "60000", "19740"]
        mock_resp = Mock()
        mock_resp.json.return_value = [headers, row1, row2]
        mock_resp.raise_for_status.return_value = None
        mock_session = Mock()
        mock_session.get.return_value = mock_resp
        with tempfile.TemporaryDirectory() as out:
            result = mp.execute_pipeline(mode="live", markets=markets, year=2024, api_key="NOT_REAL",
                                        output_dir=out, session=mock_session)
            self.assertEqual(len(result["data"]), 2)
            self.assertFalse(result["manifest"]["sample_data_synthetic"])
            self.assertEqual(result["data"].loc[0, "population"], 2570000)
            call = mock_session.get.call_args
            self.assertEqual(call.kwargs["params"]["for"], mp.GEO_FIELD + ":*")
            manifest = Path(out, "run_manifest.json").read_text()
            self.assertNotIn("NOT_REAL", manifest)

    def test_optional_bls_uses_msa_workbook_and_keeps_suppression(self):
        import zipfile
        example = pd.DataFrame({
            "AREA": ["12420", "12420", "12420"],
            "OCC_CODE": ["00-0000", "11-0000", "13-0000"],
            "OCC_TITLE": ["All Occupations", "Management Occupations", "Business Operations"],
            "O_GROUP": ["total", "major", "major"],
            "TOT_EMP": ["1000", "200", "**"],
        })
        with tempfile.TemporaryDirectory() as d:
            zip_path = Path(d) / "oesm25ma.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("oesm25ma/MSA_M2025_dl.xlsx", b"test placeholder")
                archive.writestr("oesm25ma/BOS_M2025_dl.xlsx", b"test placeholder")
            with patch.object(mp.pd, "read_excel", return_value=example) as reader:
                result = mp.load_bls_oews(zip_path, {"12420": "Austin"})
            self.assertEqual(len(result), 2)
            self.assertEqual(float(result.loc[0, "employment_share_pct"]), 20.0)
            self.assertTrue(pd.isna(result.loc[1, "employment_share_pct"]))
            self.assertEqual(reader.call_count, 1)

    def test_no_key_in_live_mode_fails_fast(self):
        with patch.object(mp, "get_census_key", return_value=None), tempfile.TemporaryDirectory() as out:
            with self.assertRaisesRegex(ValueError, "CENSUS_API_KEY"):
                mp.execute_pipeline(mode="live", output_dir=out)

    def test_sample_output_matches_fresh_demo(self):
        with tempfile.TemporaryDirectory() as out:
            result = mp.execute_pipeline(mode="demo", output_dir=out)
            expected = pd.read_csv(Path(__file__).resolve().parents[1] / "examples/demo_output/market_indicators.csv", dtype={"cbsa": str})
            pd.testing.assert_frame_equal(result["data"], expected, check_dtype=False)

    def test_repeated_market_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            mp.validate_markets({"1": "first", "00001": "second"})


if __name__ == "__main__":
    unittest.main()
