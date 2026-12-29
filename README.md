# Data Quality Checker

A small Python tool. Give it a CSV file and a rules file. It checks every rule and writes a report that shows which rows are bad and why.

> **Practice project.** The sample customer file is made up by a script, with problems planted on purpose.

![Sample report](docs/sample_report.png)

## Why this is useful

Before a migration or a report, you need to know if the data is clean. Doing this by hand in Excel is slow and nobody can repeat it. Here the rules are written once in a JSON file, so anyone can run the same checks on every new file.

## How to run

```
pip install pandas
python dq_checker.py --data sample_data/customers.csv --rules rules/customers_rules.json --out output
```

It writes:
- `output/dq_report.html`: the report above
- `output/dq_failures.csv`: one line for every bad value, with its row number (so you can find it in the file)

The exit code is 1 if any rule marked "error" fails, so it can stop a pipeline.

## The rules

| Rule | What it finds |
|---|---|
| `not_null` | Blank or space-only values |
| `unique` | Every row that shares a value with another row |
| `regex` | Values that do not match a pattern (email, phone, id format) |
| `allowed_values` | Values outside a list (for example state codes) |
| `range` | Numbers outside min/max, and text where a number should be |
| `date_format` | Impossible or wrongly formatted dates (also: not in the future) |
| `length` | Too short or too long |
| `foreign_key` | Values that do not exist in another file |
| `no_spaces_around` | Leading or trailing spaces |
| `no_duplicate_rows` | Exact duplicate rows (table level) |
| `row_count_between` | File is empty or too big (table level) |

A rule can be marked `"severity": "warning"`. It is shown in the report but does not fail the run.

Example of a rules file:

```json
{
  "columns": {
    "age":   [{"check": "range", "min": 18, "max": 100}],
    "state": [{"check": "allowed_values", "values": ["GA", "TX", "IL"]}]
  },
  "table_checks": [{"check": "no_duplicate_rows"}]
}
```

## How it was tested

`make_sample_data.py` plants a known number of bad rows for each rule (for example 15 bad emails, 14 bad dates, 5 duplicate rows). The test `test_checker_finds_exactly_the_planted_problems` checks that the tool reports exactly those numbers, and that every rule with nothing planted passes. There are also unit tests for each rule.

```
python -m pytest -q
11 passed
```

## Sample result

On the 505-row sample file: 4 rules passed, 9 failed, 1 warning. For example: 15 bad emails, 14 bad dates, 15 ages out of range (text or outside 18 to 100), 9 invalid state codes, 7 region ids that do not exist in `regions.csv`, and 5 exact duplicate rows.

## Skills shown

Python (pandas, argparse, regex), data quality rules, writing tests, report generation (HTML and CSV), and thinking about how a check can be repeated and automated.
