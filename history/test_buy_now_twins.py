#!/usr/bin/env python3
"""Checks for metrics.drop_buy_now_twins (2026-12-01): alt.xyz recorded many Fanatics Collect Buy Now
sales twice (same listing, day and price) from Dec 2025 to early Apr 2026. With a NOT_PAID / RELISTED copy
the "ok" copy goes; with two "ok" copies one stays; anything else is left alone.

    python3 history/test_buy_now_twins.py

Plain asserts, no pytest."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics  # noqa: E402

D0 = date(2026, 1, 10)
BN = "https://www.fanaticscollect.com/buy-now/6fcbb29c-6471-463c-9194-7cdab4ec5cb2"
BN2 = "https://www.fanaticscollect.com/buy-now/09e2ab27-a137-4570-9297-eb8c3a0a3eeb"


def day(n):
    return D0 + timedelta(days=n)


def sale(n, price, status="ok", url=BN, source="PWCC Fixed Price", sale_type="BEST_OFFER"):
    return (day(n), price, source, sale_type, status, url)


def test_is_fanatics_buy_now():
    assert metrics.is_fanatics_buy_now(BN)
    assert metrics.is_fanatics_buy_now(BN.replace("www.", ""))
    assert not metrics.is_fanatics_buy_now("https://www.fanaticscollect.com/weekly-auction/abc")
    assert not metrics.is_fanatics_buy_now("https://sales-history.pwccmarketplace.com/buy-now/abc")
    assert not metrics.is_fanatics_buy_now("https://www.ebay.com/itm/123456789012?nordt=true")
    assert not metrics.is_fanatics_buy_now("")


def test_unpaid_twin_drops_the_ok_copy():
    rows = [sale(0, 64000.0, "NOT_PAID"), sale(0, 64000.0)]
    kept, unpaid, dupes = metrics.drop_buy_now_twins(rows)
    assert kept == [sale(0, 64000.0, "NOT_PAID")] and (unpaid, dupes) == (1, 0), kept
    kept, unpaid, _ = metrics.drop_buy_now_twins([sale(0, 500.0), sale(0, 500.0, "RELISTED")])   # order does not matter
    assert kept == [sale(0, 500.0, "RELISTED")] and unpaid == 1, kept


def test_two_ok_copies_count_once():
    kept, unpaid, dupes = metrics.drop_buy_now_twins([sale(0, 71.0), sale(0, 71.0), sale(1, 90.0, url=BN2)])
    assert kept == [sale(0, 71.0), sale(1, 90.0, url=BN2)] and (unpaid, dupes) == (0, 1), kept


def test_other_rows_are_left_alone():
    rows = [
        sale(0, 100.0), sale(1, 100.0, "NOT_PAID"),                                 # same listing, another day: a resale can be real
        sale(2, 200.0, url=BN2), sale(2, 210.0, "NOT_PAID", url=BN2),               # another price
        sale(3, 300.0, "PENDING", url=BN + "x"), sale(3, 300.0, url=BN + "x"),      # pending is not "did not complete"
        sale(4, 50.0, url="https://www.ebay.com/itm/1"), sale(4, 50.0, url="https://www.ebay.com/itm/1"),   # eBay multi-copy listing
        sale(5, 60.0, "NOT_PAID", url="https://www.ebay.com/itm/2"), sale(5, 60.0, url="https://www.ebay.com/itm/2"),
        sale(6, 70.0, "NOT_PAID", url="https://www.fanaticscollect.com/weekly-auction/x", source="PWCC Weekly Auctions", sale_type="AUCTION"),
        sale(6, 70.0, url="https://www.fanaticscollect.com/weekly-auction/x", source="PWCC Weekly Auctions", sale_type="AUCTION"),
        sale(7, 80.0, "NOT_PAID", url=BN2), sale(7, 80.0, "NOT_PAID", url=BN2),     # no ok copy: nothing to drop
    ]
    kept, unpaid, dupes = metrics.drop_buy_now_twins(rows)
    assert kept is rows and (unpaid, dupes) == (0, 0), kept


def test_clean_grade_counts_the_sale_once_and_keeps_the_unpaid_copy():
    ebay = [(day(-30 + i), 100.0 + i, "eBay", "", "ok", f"https://www.ebay.com/itm/{1000 + i}") for i in range(6)]
    raw = {"a": ebay + [sale(0, 120.0, "NOT_PAID"), sale(0, 120.0)],     # unpaid twin: the ok copy is not a clean sale
           "b": ebay + [sale(0, 130.0, url=BN2), sale(0, 130.0, url=BN2)]}   # two ok copies: one clean sale
    by_asset, n, _, raw_out, _, _ = metrics.clean_grade("10.0", raw)
    assert [r[1] for r in by_asset["a"]] == [100.0, 101.0, 102.0, 103.0, 104.0, 105.0], by_asset["a"]
    assert [r[1] for r in by_asset["b"]][-1] == 130.0 and len(by_asset["b"]) == 7, by_asset["b"]
    assert n == 13, n
    assert [(r[1], r[4]) for r in raw_out["a"][-1:]] == [(120.0, "NOT_PAID")] and len(raw_out["a"]) == 7   # recent_sales still shows it, unpaid
    assert len(raw_out["b"]) == 7


if __name__ == "__main__":
    test_is_fanatics_buy_now()
    test_unpaid_twin_drops_the_ok_copy()
    test_two_ok_copies_count_once()
    test_other_rows_are_left_alone()
    test_clean_grade_counts_the_sale_once_and_keeps_the_unpaid_copy()
    print("all Buy Now twin checks passed")
