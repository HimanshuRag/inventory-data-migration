"""Tests for VR-08 (last_count_date must be a real ISO date and not after cut-over).

Run from the repository root:
    python -m pytest tests -v
or without pytest:
    python tests/test_vr08_dates.py

The test takes the VR-08 SELECT from sql/02_validation_checks.sql and runs it
against an in-memory copy of fact_stock_on_hand, so the migrated database is not modified.
"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql" / "02_validation_checks.sql").read_text()

INVALID = [
    "2026-02-31",        # 31 February: DATE() rolls it to 2026-03-03
    "2026-02-29",        # 2026 is not a leap year: rolled to 2026-03-01
    "2026-04-31",        # 31 April: rolled to 2026-05-01
    "2026-06-00",        # day zero
    "2026-13-01",        # month 13
    "2026-00-10",        # month zero
    "31/08/2026",        # not ISO
    "2026-8-1",          # not zero-padded
    "2026-08-31 ",       # trailing space
    "2026-08-31T00:00",  # timestamp, not a date
    "20260831",          # no separators
    "2026-09-01",        # valid date, but after cut-over 2026-08-31
]
VALID = [
    "2026-08-31",        # cut-over date itself
    "2026-06-01",
    "2026-08-11",
    "2024-02-29",        # real leap day
    None,                # missing count date is not checked (derived rows)
]


def vr08_statement() -> str:
    """Return the VR-08 SELECT, including its leading comment lines."""
    blocks = SQL.split("UNION ALL")
    matches = [b for b in blocks if "'VR-08'" in b]
    assert len(matches) == 1
    stmt = matches[0].strip()
    return stmt[:-1] if stmt.endswith(";") else stmt


def run_vr08(dates) -> tuple:
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE fact_stock_on_hand (last_count_date TEXT)")
    con.executemany("INSERT INTO fact_stock_on_hand VALUES (?)", [(d,) for d in dates])
    row = con.execute(vr08_statement()).fetchone()
    con.close()
    return row  # check_id, rule, records_checked, failed


def test_each_invalid_date_fails():
    for d in INVALID:
        _, _, checked, failed = run_vr08([d])
        assert checked == 1
        assert failed == 1, f"{d!r} should fail VR-08"


def test_valid_dates_and_null_pass():
    for d in VALID:
        _, _, _, failed = run_vr08([d])
        assert failed == 0, f"{d!r} should pass VR-08"


def test_mixed_batch_counts_only_invalid_dates():
    _, _, checked, failed = run_vr08(INVALID + VALID)
    assert checked == len(INVALID) + len(VALID) - 1  # NULL is not counted
    assert failed == len(INVALID)


def test_migrated_database_still_passes():
    db = ROOT / "data" / "target" / "migration.db"
    if not db.exists():
        return
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    _, _, checked, failed = con.execute(vr08_statement()).fetchone()
    con.close()
    assert checked == 1594
    assert failed == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
