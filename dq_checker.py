"""A small data quality checker.

You give it a CSV file and a rules file (JSON). It checks every rule, then writes:
  - a summary in the terminal
  - dq_report.html   (easy to read)
  - dq_failures.csv  (every failing row: row number, column, rule, value)

Run:
  python dq_checker.py --data sample_data/customers.csv --rules rules/customers_rules.json --out output

Exit code is 1 if any rule with severity "error" fails, so it can be used in a pipeline.
"""
import argparse
import html
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------- helpers
def load_csv(path):
    """Read everything as text. A blank cell counts as missing."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def is_null(series):
    return series.str.strip() == ""


def parse_dates(series, fmt):
    return pd.to_datetime(series, format=fmt, errors="coerce")


# ---------------------------------------------------------------- column checks
# Each function returns a boolean Series: True = this row FAILS the rule.
def check_not_null(df, col, rule, base):
    return is_null(df[col])


def check_unique(df, col, rule, base):
    nn = ~is_null(df[col])
    return nn & df[col].duplicated(keep=False)  # every row that shares the value


def check_regex(df, col, rule, base):
    nn = ~is_null(df[col])
    ok = df[col].str.fullmatch(rule["pattern"])
    return nn & ~ok.fillna(False)


def check_allowed_values(df, col, rule, base):
    nn = ~is_null(df[col])
    return nn & ~df[col].isin(rule["values"])


def check_range(df, col, rule, base):
    nn = ~is_null(df[col])
    num = pd.to_numeric(df[col], errors="coerce")
    bad = num.isna()                      # not a number at all
    if "min" in rule:
        bad |= num < rule["min"]
    if "max" in rule:
        bad |= num > rule["max"]
    return nn & bad


def check_date_format(df, col, rule, base):
    nn = ~is_null(df[col])
    parsed = parse_dates(df[col], rule.get("format", "%Y-%m-%d"))
    bad = parsed.isna()
    if rule.get("not_future"):
        bad |= parsed > pd.Timestamp(datetime.now())
    if "min" in rule:
        bad |= parsed < pd.Timestamp(rule["min"])
    return nn & bad


def check_length(df, col, rule, base):
    nn = ~is_null(df[col])
    n = df[col].str.strip().str.len()
    bad = pd.Series(False, index=df.index)
    if "min" in rule:
        bad |= n < rule["min"]
    if "max" in rule:
        bad |= n > rule["max"]
    return nn & bad


def check_foreign_key(df, col, rule, base):
    nn = ~is_null(df[col])
    ref = load_csv(base / rule["file"])
    return nn & ~df[col].isin(set(ref[rule["column"]]))


def check_no_leading_trailing_space(df, col, rule, base):
    return df[col] != df[col].str.strip()


COLUMN_CHECKS = {
    "not_null": check_not_null,
    "unique": check_unique,
    "regex": check_regex,
    "allowed_values": check_allowed_values,
    "range": check_range,
    "date_format": check_date_format,
    "length": check_length,
    "foreign_key": check_foreign_key,
    "no_spaces_around": check_no_leading_trailing_space,
}


# ---------------------------------------------------------------- table checks
def table_no_duplicate_rows(df, rule):
    return df.duplicated(keep="first")


def table_row_count(df, rule):
    n = len(df)
    ok = rule.get("min", 0) <= n <= rule.get("max", float("inf"))
    return pd.Series(False if ok else True, index=df.index[:1] if len(df) else [0])


TABLE_CHECKS = {"no_duplicate_rows": table_no_duplicate_rows, "row_count_between": table_row_count}


# ---------------------------------------------------------------- run
def run(df, rules, base):
    """Returns (results, failures). results = one dict per rule. failures = one dict per failing cell/row."""
    results, failures = [], []

    def record(column, check, severity, fail_mask, detail):
        n = int(fail_mask.sum())
        examples = df.loc[fail_mask, column].head(5).tolist() if column in df.columns else []
        results.append({"column": column, "check": check, "detail": detail, "severity": severity,
                        "failed": n, "pct": round(100 * n / max(len(df), 1), 2),
                        "status": "PASS" if n == 0 else ("FAIL" if severity == "error" else "WARN"),
                        "examples": examples})
        for idx in df.index[fail_mask]:
            failures.append({"row_number": idx + 2, "column": column, "check": check, "severity": severity,
                             "value": df.at[idx, column] if column in df.columns else ""})

    for col, col_rules in rules.get("columns", {}).items():
        if col not in df.columns:
            results.append({"column": col, "check": "column_exists", "detail": "column is missing from the file",
                            "severity": "error", "failed": 1, "pct": 100.0, "status": "FAIL", "examples": []})
            continue
        for rule in col_rules:
            fn = COLUMN_CHECKS[rule["check"]]
            detail = ", ".join(f"{k}={v}" for k, v in rule.items() if k not in ("check", "severity"))
            record(col, rule["check"], rule.get("severity", "error"), fn(df, col, rule, base), detail)

    for rule in rules.get("table_checks", []):
        mask = TABLE_CHECKS[rule["check"]](df, rule)
        mask = mask.reindex(df.index, fill_value=False)
        n = int(mask.sum())
        results.append({"column": "(whole table)", "check": rule["check"],
                        "detail": ", ".join(f"{k}={v}" for k, v in rule.items() if k not in ("check", "severity")),
                        "severity": rule.get("severity", "error"), "failed": n,
                        "pct": round(100 * n / max(len(df), 1), 2),
                        "status": "PASS" if n == 0 else ("FAIL" if rule.get("severity", "error") == "error" else "WARN"),
                        "examples": []})
        for idx in df.index[mask]:
            failures.append({"row_number": idx + 2, "column": "(whole table)", "check": rule["check"],
                             "severity": rule.get("severity", "error"), "value": ""})
    return results, failures


# ---------------------------------------------------------------- report
def write_html(path, dataset, n_rows, results):
    passed = sum(r["status"] == "PASS" for r in results)
    colors = {"PASS": "#2e7d32", "FAIL": "#c62828", "WARN": "#ef6c00"}
    rows = ""
    for r in results:
        ex = html.escape(", ".join(repr(x) for x in r["examples"]))
        rows += (f"<tr><td>{html.escape(r['column'])}</td><td>{html.escape(r['check'])}</td>"
                 f"<td>{html.escape(r['detail'])}</td><td>{r['severity']}</td><td style='text-align:right'>{r['failed']:,}</td>"
                 f"<td style='text-align:right'>{r['pct']}%</td>"
                 f"<td style='color:{colors[r['status']]};font-weight:bold'>{r['status']}</td><td>{ex}</td></tr>")
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Data quality report</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:30px;color:#222}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{border:1px solid #ddd;padding:6px 8px;text-align:left}}
th{{background:#1f3a5f;color:#fff}}tr:nth-child(even){{background:#f6f8fb}}.k{{display:inline-block;margin-right:30px}}
.k b{{font-size:26px}}</style></head><body>
<h1>Data quality report: {html.escape(dataset)}</h1>
<p>Generated {datetime.now():%Y-%m-%d %H:%M}</p>
<div><span class="k"><b>{n_rows:,}</b><br>rows checked</span><span class="k"><b>{len(results)}</b><br>rules</span>
<span class="k"><b style="color:#2e7d32">{passed}</b><br>passed</span>
<span class="k"><b style="color:#c62828">{sum(r['status']=='FAIL' for r in results)}</b><br>failed</span>
<span class="k"><b style="color:#ef6c00">{sum(r['status']=='WARN' for r in results)}</b><br>warnings</span></div><br>
<table><tr><th>Column</th><th>Rule</th><th>Settings</th><th>Severity</th><th>Rows failed</th><th>% of rows</th><th>Status</th><th>Examples of bad values</th></tr>
{rows}</table></body></html>"""
    Path(path).write_text(page, encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a CSV file against a set of data quality rules.")
    ap.add_argument("--data", required=True, help="CSV file to check")
    ap.add_argument("--rules", required=True, help="JSON file with the rules")
    ap.add_argument("--out", default="output", help="folder for the reports")
    a = ap.parse_args(argv)

    df = load_csv(a.data)
    rules = json.loads(Path(a.rules).read_text())
    base = Path(a.rules).resolve().parent.parent  # paths inside rules are relative to the project folder
    results, failures = run(df, rules, base)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_html(out / "dq_report.html", rules.get("dataset", Path(a.data).stem), len(df), results)
    pd.DataFrame(failures, columns=["row_number", "column", "check", "severity", "value"]).to_csv(out / "dq_failures.csv", index=False)

    print(f"\nData quality: {rules.get('dataset', a.data)}  ({len(df):,} rows)\n")
    print(f"{'STATUS':6} {'COLUMN':16} {'RULE':18} {'FAILED':>7} {'%':>7}")
    for r in results:
        print(f"{r['status']:6} {r['column']:16} {r['check']:18} {r['failed']:>7,} {r['pct']:>6}%")
    errors = sum(r["status"] == "FAIL" for r in results)
    print(f"\n{sum(r['status']=='PASS' for r in results)} passed, {errors} failed, {sum(r['status']=='WARN' for r in results)} warnings")
    print(f"Reports written to {out}/")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
