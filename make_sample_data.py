"""Makes a sample customer file with planted problems, and a small regions file.
Also writes sample_data/planted_issues.json: how many bad rows were planted for each rule.
The tests check that the checker finds exactly these numbers.

Run:  python make_sample_data.py
"""
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(11)
OUT = Path(__file__).parent / "sample_data"
OUT.mkdir(exist_ok=True)

STATES = ["GA", "TX", "IL", "CA", "NY", "WA", "FL", "OH"]
regions = [("R1", "North"), ("R2", "South"), ("R3", "East"), ("R4", "West")]
with open(OUT / "regions.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["region_id", "region_name"])
    w.writerows(regions)

rows = []
for i in range(1, 501):
    rows.append({
        "customer_id": f"C{i:05d}",
        "name": f"Customer {i:04d}",
        "email": f"customer{i}@example.com",
        "phone": f"{random.randint(200, 999)}-{random.randint(200, 999)}-{random.randint(1000, 9999)}",
        "age": str(random.randint(21, 80)),
        "state": random.choice(STATES),
        "signup_date": (date(2022, 1, 1) + timedelta(days=random.randint(0, 1000))).isoformat(),
        "region_id": random.choice(regions)[0],
        "credit_limit": str(random.choice([1000, 2500, 5000, 10000])),
    })

# Rows 0..449 receive the planted problems. Rows 450..499 stay clean and are used for duplicates.
pool = list(range(450))
random.shuffle(pool)
def take(n):
    return [pool.pop() for _ in range(n)]

planted = {}
for i in take(12):
    rows[i]["name"] = ""
planted["name / not_null"] = 12
for i in take(15):
    rows[i]["email"] = random.choice(["john.example.com", "anna@", "@mail.com", "bob smith@x.com", "kate@@x.com"])
planted["email / regex"] = 15
for i in take(6):
    rows[i]["phone"] = random.choice(["12345", "555-1234", "(404) 555 0101", "abcdefghij"])
planted["phone / regex"] = 6
for i in take(10):
    rows[i]["age"] = random.choice(["0", "-3", "150", "17", "999"])
for i in take(5):
    rows[i]["age"] = "abc"
planted["age / range"] = 15
for i in take(9):
    rows[i]["state"] = random.choice(["XX", "Georgia", "ga", "99"])
planted["state / allowed_values"] = 9
for i in take(14):
    rows[i]["signup_date"] = random.choice(["31/02/2024", "2024-13-01", "N/A", "2024/05/06", "20240506"])
planted["signup_date / date_format"] = 14
for i in take(7):
    rows[i]["region_id"] = "R9"
planted["region_id / foreign_key"] = 7
for i in take(4):
    rows[i]["name"] = " " + rows[i]["name"]  # leading space
planted["name / no_spaces_around"] = 4

# 8 rows get an id that already belongs to another (clean) row: both rows fail "unique" -> 16 rows
originals = list(range(450, 458))
for src, i in zip(originals, take(8)):
    rows[i]["customer_id"] = rows[src]["customer_id"]
# 5 exact duplicate rows of clean rows: the copy fails no_duplicate_rows, both rows fail "unique" -> 10 rows
for src in range(490, 495):
    rows.append(dict(rows[src]))
planted["customer_id / unique"] = 16 + 10
planted["(whole table) / no_duplicate_rows"] = 5

random.shuffle(rows)  # do not leave the problems in a neat order
with open(OUT / "customers.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

(OUT / "planted_issues.json").write_text(json.dumps(planted, indent=2))
print(f"customers.csv: {len(rows)} rows")
print(json.dumps(planted, indent=2))
