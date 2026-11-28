#!/usr/bin/env python3
"""Checks for history/sale_history.py (2026-11-28): every sale at every grade with the outlier
filter's high / low verdict, and the generation + pointer publish on a release.

    python3 history/test_sale_history.py
"""
import csv
import hashlib
import json
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sale_history                            # noqa: E402

SALE_COLS = ["asset_id", "date", "price", "grading_company", "grade", "source", "sale_type", "url", "label",
             "subject_to_change", "skipped_reason", "alt_tx_id"]
A, B = "aa000000-0000-0000-0000-000000000001", "bb000000-0000-0000-0000-000000000002"


def _sale(aid, day, price, grade="10.0", url=None, skipped="", source="eBay", company="PSA"):
    return {"asset_id": aid, "date": day, "price": str(price), "grading_company": company, "grade": grade,
            "source": source, "sale_type": "AUCTION", "url": url or f"https://www.ebay.com/itm/{abs(hash((aid, day, price, grade))) % 10**12}",
            "label": "", "subject_to_change": "False", "skipped_reason": skipped, "alt_tx_id": ""}


def _history(tmp, rows):
    h = Path(tmp) / "history"
    (h / "sales").mkdir(parents=True)
    (h / "daily").mkdir()
    with open(h / "sales" / "2026-11.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SALE_COLS)
        w.writeheader()
        w.writerows(rows)
    return h


def _rows(out):
    rows = []
    for p in sorted(Path(out).glob("*.csv")):
        with open(p, newline="", encoding="utf-8") as f:
            rows.extend(csv.DictReader(f))
    return rows


ROWS = (
    # card A at PSA 10: a steady $100 card, one junk low, one lone high, an unpaid sale, a PWCC mirror pair
    [_sale(A, f"2026-10-{d:02d}", 100 + d) for d in range(1, 9)]
    + [_sale(A, "2026-10-10", 5),                                   # 1/20x: held low
       _sale(A, "2026-10-12", 104),
       _sale(A, "2026-10-14", 900),                                 # 8.6x, never confirmed: held high
       _sale(A, "2026-10-15", 103, skipped="NOT_PAID"),            # not completed: blank, status kept
       _sale(A, "2026-10-20", 106, source="PWCC Weekly Auctions", url="https://www.fanaticscollect.com/weekly/x1"),
       _sale(A, "2026-10-20", 106, source="PWCC Weekly Auctions", url="https://www.pwccmarketplace.com/weekly-auctions/x1"),
       _sale(A, "2026-10-21", 102, grade="9.0"),                    # another grade, same card
       _sale(A, "2026-10-22", 40, grade="8.5"),
       _sale(A, "2026-10-23", 40, grade="8.5", company="BGS")]     # not PSA: left out
    # card B at PSA 10: a confirmed jump (two highs) is accepted, not held
    + [_sale(B, f"2026-10-{d:02d}", 50) for d in range(1, 6)]
    + [_sale(B, "2026-10-07", 400), _sale(B, "2026-10-08", 420)]
)


def test_build_marks_high_and_low():
    with tempfile.TemporaryDirectory() as tmp:
        h = _history(tmp, ROWS)
        st = sale_history.build(h, Path(tmp) / "out")
        rows = _rows(Path(tmp) / "out")
        assert [r for r in rows if r["asset_id"] == A and r["grade"] == "8.5"] and not any(r["price"] == "40" and r["date"] == "2026-10-23" for r in rows)
        a10 = [r for r in rows if r["asset_id"] == A and r["grade"] == "10.0"]
        by = {(r["date"], r["price"]): r for r in a10}
        assert by[("2026-10-10", "5")]["outlier"] == "low", by[("2026-10-10", "5")]
        assert by[("2026-10-14", "900")]["outlier"] == "high"
        assert by[("2026-10-15", "103")]["status"] == "NOT_PAID" and by[("2026-10-15", "103")]["outlier"] == ""
        assert by[("2026-10-12", "104")]["outlier"] == ""
        assert sum(1 for r in a10 if r["date"] == "2026-10-20") == 1          # the PWCC mirror copy is out
        assert all(r["url"].endswith("?nordt=true") for r in a10 if "ebay.com/itm" in r["url"])
        b10 = [r for r in rows if r["asset_id"] == B]
        assert all(r["outlier"] == "" for r in b10), b10                       # a confirmed jump is not held
        # order: by card, PSA 10 first, then by date
        grades = [r["grade"] for r in rows if r["asset_id"] == A]
        assert grades == sorted(grades, key=float, reverse=True)
        assert [r["date"] for r in a10] == sorted(r["date"] for r in a10)
        assert st == {"rows": len(rows), "cards": 2, "shards": 2, "held_high": 1, "held_low": 1}, st
        man = json.loads((Path(tmp) / "out" / "manifest.json").read_text())
        assert man["columns"] == sale_history.COLS and set(man["shards"]) == {"aa", "bb"}


def test_publish_generations_pointer_and_skip():
    with tempfile.TemporaryDirectory() as tmp:
        h = _history(tmp, ROWS)
        rel = Path(tmp) / "release"
        cfg = sale_history.Config({"STORE_BACKEND": f"dir:{rel}", "STORE_REPO": "o/r", "STORE_RETRY_WAIT": "0"})
        p1 = sale_history.publish(cfg, h, workdir=tmp)
        assert p1["generation"] == 1 and p1["rows"] > 0 and p1["url"] == f"https://github.com/o/r/releases/download/sale-history/{p1['asset']}"
        ptr = json.loads((rel / sale_history.POINTER).read_text())
        assert ptr == p1
        tb = rel / p1["asset"]
        assert hashlib.sha256(tb.read_bytes()).hexdigest() == p1["sha256"] and tb.stat().st_size == p1["bytes"]
        with tarfile.open(tb) as tar:
            names = sorted(tar.getnames())
        assert names == ["sale_history/aa.csv", "sale_history/bb.csv", "sale_history/manifest.json"], names
        # unchanged store: nothing new
        assert sale_history.publish(cfg, h, workdir=tmp)["generation"] == 1
        assert len(sale_history.generations(cfg.backend())) == 1
        # a new sale, then another: generations 2 and 3, only the newest two kept
        for n, day in ((2, "2026-11-01"), (3, "2026-11-02")):
            with open(h / "sales" / "2026-11.csv", "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=SALE_COLS).writerow(_sale(A, day, 105))
            assert sale_history.publish(cfg, h, workdir=tmp)["generation"] == n
        assert [g for g, _, _ in sale_history.generations(cfg.backend())] == [3, 2]
        # a flag change alone makes a new generation too
        (h / "flagged_sales.csv").write_text("asset_id,grade,date,price,url,note\n")
        assert sale_history.publish(cfg, h, workdir=tmp)["generation"] == 4
        assert sale_history.publish(cfg, h, workdir=tmp, force=True)["generation"] == 5


def test_publish_refuses_without_store_or_a_shrunk_build():
    with tempfile.TemporaryDirectory() as tmp:
        h = _history(tmp, ROWS)
        rel = Path(tmp) / "release"
        cfg = sale_history.Config({"STORE_BACKEND": f"dir:{rel}", "STORE_REPO": "o/r", "STORE_RETRY_WAIT": "0", "STORE_UPLOAD_TRIES": "1"})
        assert sale_history.publish(cfg, h, workdir=tmp)["generation"] == 1
        empty = Path(tmp) / "empty"
        (empty / "sales").mkdir(parents=True)
        assert sale_history.publish(cfg, empty, workdir=tmp) is None             # no store pulled: nothing
        with open(h / "sales" / "2026-11.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=SALE_COLS)
            w.writeheader()
            w.writerows(ROWS[:3])
        try:
            sale_history.publish(cfg, h, workdir=tmp)
            raise AssertionError("a shrunk build was published")
        except sale_history.store.StoreError as e:
            assert "refusing" in str(e)
        assert json.loads((rel / sale_history.POINTER).read_text())["generation"] == 1
        assert [g for g, _, _ in sale_history.generations(cfg.backend())] == [1]


def test_local_mode_publishes_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        h = _history(tmp, ROWS)
        assert sale_history.publish(sale_history.Config({"STORE_MODE": "local"}), h) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
