#!/usr/bin/env python3
"""Checks for history/title_grade.py (2026-12-05): which eBay URL slugs hold a
sale as WRONG_GRADE, that metrics.load_sales / all_grades.load_sales give that status and keep the sale out
of the clean sales.

    python3 history/test_title_grade.py

Plain asserts, no pytest."""
import csv
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "history"))
import all_grades                 # noqa: E402
import ingest                     # noqa: E402
import metrics                    # noqa: E402
import title_grade as tg          # noqa: E402

A = "0a" + "0" * 34
E = "https://www.ebay.com/itm/"


def test_wrong_grade():
    cases = [
        # (slug, sale grade, held?)
        ("2000-Pokemon-Gym-Heroes-1st-Edition-Holo-Erikas-Clefable-3-132-PSA-9-MINT-", "8.0", True),
        ("2000-Pokemon-Gym-Heroes-1st-Edition-Holo-Erikas-Clefable-3-132-PSA-9-MINT-", "9.0", False),
        ("2000-Pokemon-Game-Computer-Search-Base-Set-2-PSA9-", "8.0", True),                 # fused "psa9"
        ("Pokemon-PSA-GEM-MT-10-Pikachu-", "9.0", True),                                      # grade words skipped
        ("1999-Pokemon-Fossil-12-Moltres-Holo-1st-Edition-NEAR-MINT-MINT-PSA-8-5-", "8.5", False),
        ("1999-Pokemon-Fossil-12-Moltres-Holo-1st-Edition-NEAR-MINT-MINT-PSA-8-5-", "8.0", False),   # 8-5: 8.5, or 8 + card number 5
        ("1999-Pokemon-Fossil-12-Moltres-Holo-1st-Edition-NEAR-MINT-MINT-PSA-8-5-", "9.0", True),
        ("2019-pokemon-hidden-fates-moltres-zapdos-articuno-secret-rare-psa-1-", "10.0", False),     # last word: maybe cut from "psa-10"
        ("Charizard-Holo-Dragon-Majesty-Sun-Moon-2018-Pokemon-Mint-9-PSA-3-70-", "9.0", False),     # 9 before psa, 3 after: two grades
        ("Pokemon-PSA-9-and-PSA-10-lot-", "8.0", False),                                     # two grades: left alone
        ("PSA-1st-Edition-Holographic-Vaporeon-1999-Pokemon-Card-", "3.0", False),           # "1st" is no grade
        ("Pokemon-Charizard-4-102-Holo-PSA-9-PSA-9-", "8.0", True),                          # one grade named twice
    ]
    for slug, g, want in cases:
        assert tg.wrong_grade(f"{E}{slug}/123456789012", g) is want, (slug, g, tg.slug_mentions(f"{E}{slug}/123456789012"))
    for url in (f"{E}123456789012", f"{E}123456789012?nordt=true", "https://goldin.co/item/psa-9-charizard", "", None):
        assert tg.wrong_grade(url, "8.0") is False, url
    print("wrong_grade ok")


def _store(tmp, sales):
    store = Path(tmp) / "history"
    (store / "sales").mkdir(parents=True)
    rows = [{"asset_id": A, "date": d_, "price": p, "grading_company": "PSA", "grade": g, "source": "eBay", "sale_type": "AUCTION",
             "url": u, "skipped_reason": st} for d_, p, g, u, st in sales]
    ingest.write_csv_atomic(store / "sales" / "2026-10.csv", ingest.SALE_COLS, rows)
    return store


def test_load_sales_and_recent():
    """A PSA 8 sale whose slug says PSA 9 is WRONG_GRADE in both loaders: out of the clean sales, never the newest
    listed sale."""
    sales = [("2026-10-01", "100", "8.0", f"{E}Charizard-4-102-PSA-8-/100000000001", ""),
             ("2026-10-02", "105", "8.0", f"{E}100000000002", ""),
             ("2026-10-03", "98", "8.0", f"{E}100000000003", ""),
             ("2026-10-04", "102", "8.0", f"{E}100000000004", ""),
             ("2026-10-05", "101", "8.0", f"{E}100000000005", ""),
             ("2026-10-06", "900", "8.0", f"{E}Charizard-4-102-PSA-9-Mint-/100000000006", ""),   # titled PSA 9: WRONG_GRADE
             ("2026-10-07", "2000", "8.0", f"{E}100000000007", ""),                              # held high
             ("2026-10-08", "5", "8.0", f"{E}100000000008", ""),                                 # held low
             ("2026-10-09", "950", "8.0", f"{E}Charizard-PSA-9-/100000000009", "REMOVED")]       # REMOVED keeps its mark
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, sales)
        for by in (all_grades.load_sales(store, None, ["8.0"])["8.0"],):
            clean, _, _, raw, held_high, _ = by
            st = {(t[0].isoformat(), t[1]): t[4] for t in raw[A]}
            assert st[("2026-10-06", 900.0)] == tg.WRONG_GRADE and st[("2026-10-09", 950.0)] == "REMOVED", st
            assert st[("2026-10-01", 100.0)] == "ok", "slug names this card's own grade"
            assert (date(2026, 10, 6), 900.0) not in {(t[0], t[1]) for t in clean[A]}
            assert [(t[0].isoformat(), t[1]) for t in held_high[A]] == [("2026-10-07", 2000.0)], held_high
            status, newer = metrics.newest_listed(raw[A])
            assert newer is None and status == "completed", (status, newer)
        print("load_sales ok")


if __name__ == "__main__":
    test_wrong_grade()
    test_load_sales_and_recent()
    print("all title-grade checks passed")
