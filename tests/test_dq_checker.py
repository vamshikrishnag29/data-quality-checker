"""Tests. Run with:  python -m pytest -q"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import dq_checker as dq  # noqa: E402


def frame(**cols):
    return pd.DataFrame({k: [str(x) for x in v] for k, v in cols.items()})


def fails(check, df, col, rule):
    return df.index[dq.COLUMN_CHECKS[check](df, col, rule, ROOT)].tolist()


def test_not_null_treats_blank_and_spaces_as_null():
    df = frame(a=["x", "", "  ", "y"])
    assert fails("not_null", df, "a", {}) == [1, 2]


def test_unique_flags_every_row_that_shares_a_value():
    df = frame(a=["1", "2", "2", "3", "3", "3"])
    assert fails("unique", df, "a", {}) == [1, 2, 3, 4, 5]


def test_unique_ignores_blanks():
    df = frame(a=["", "", "1"])
    assert fails("unique", df, "a", {}) == []


def test_range_catches_text_and_out_of_range():
    df = frame(a=["25", "17", "abc", "101", "", "100"])
    assert fails("range", df, "a", {"min": 18, "max": 100}) == [1, 2, 3]


def test_date_format_catches_impossible_dates():
    df = frame(a=["2024-02-29", "2023-02-29", "2024-13-01", "N/A", ""])
    assert fails("date_format", df, "a", {"format": "%Y-%m-%d"}) == [1, 2, 3]


def test_regex_must_match_whole_value():
    df = frame(a=["C00001", "C0001", "XC00001", ""])
    assert fails("regex", df, "a", {"pattern": r"C\d{5}"}) == [1, 2]


def test_allowed_values():
    df = frame(a=["GA", "ga", "TX", ""])
    assert fails("allowed_values", df, "a", {"values": ["GA", "TX"]}) == [1]


def test_foreign_key():
    df = frame(a=["R1", "R9", ""])
    assert fails("foreign_key", df, "a", {"file": "sample_data/regions.csv", "column": "region_id"}) == [1]


def test_missing_column_is_reported_as_failure():
    df = frame(a=["1"])
    results, _ = dq.run(df, {"columns": {"nope": [{"check": "not_null"}]}}, ROOT)
    assert results[0]["status"] == "FAIL"


def test_warning_severity_does_not_fail():
    df = frame(a=[" x"])
    results, _ = dq.run(df, {"columns": {"a": [{"check": "no_spaces_around", "severity": "warning"}]}}, ROOT)
    assert results[0]["status"] == "WARN"


def test_checker_finds_exactly_the_planted_problems():
    """The sample file was built with a known number of bad rows per rule. The checker must find the same numbers."""
    planted = json.loads((ROOT / "sample_data" / "planted_issues.json").read_text())
    df = dq.load_csv(ROOT / "sample_data" / "customers.csv")
    rules = json.loads((ROOT / "rules" / "customers_rules.json").read_text())
    results, _ = dq.run(df, rules, ROOT)
    found = {f"{r['column']} / {r['check']}": r["failed"] for r in results}
    for key, expected in planted.items():
        assert found[key] == expected, f"{key}: planted {expected}, found {found[key]}"
    # every rule that was NOT planted must pass
    for key, n in found.items():
        if key not in planted and key != "name / no_spaces_around":
            assert n == 0, f"unexpected failures in {key}: {n}"
