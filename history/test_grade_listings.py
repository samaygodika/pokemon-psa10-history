#!/usr/bin/env python3
"""Checks for live listings at every grade (2026-12-04): alt_scraper.py --grade-listings (the sliced pull of
alt.xyz's listing index at PSA 1 - 8.5), history/ingest.py ingest_grade_listings (history/
live_listings_grades.csv + .json) and history/all_grades.py build_every_card (the listing columns of
latest/grades/ and latest/live_auctions_grades.csv).

    python3 history/test_grade_listings.py

Plain asserts, no pytest. The index is faked: nothing here talks to alt.xyz."""
import csv
import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "history"))
import alt_scraper                                # noqa: E402
import ingest                                     # noqa: E402
import all_grades                                 # noqa: E402

A = "00000000-0000-0000-0000-0000000000a1"   # pop at 8 and 7; an auction and two BINs at 8
B = "11000000-0000-0000-0000-0000000000b2"   # no pop table; a BIN at 6 only -> a row for the listing alone
C = "22000000-0000-0000-0000-0000000000c3"   # not in assets.csv -> no row, whatever is listed
FAR = 999999999999


def doc(i, asset, grade_key, price, listing_type="EXTERNAL_FIXED_PRICE", house="eBay", expires=FAR, bids=None, ended=None):
    return {"id": f"live_{i}", "listingId": f"l{i}", "assetId": asset, "grade": grade_key.split("-")[1],
            "gradingCompany": "PSA", "gradeKey": grade_key, "auctionHouse": house, "listingType": listing_type,
            "price": price, "bidCount": bids, "expiresAtEpoch": expires, "hasAuctionEnded": ended,
            "url": f"https://www.ebay.com/itm/{100000000 + i}" if house == "eBay" else f"https://example.com/{i}"}


class FakeIndex:
    """alt_scraper._universal_page over a list of documents: gradeKey / price filters, price-sorted pages,
    and the real index's limit of INDEX_DEPTH hits per query."""

    def __init__(self, docs, found_extra=0):
        self.docs, self.found_extra, self.calls = docs, found_extra, 0

    def __call__(self, filter_by, page, **extra):
        self.calls += 1
        key = re.search(r"gradeKey:\[([^\]]+)\]", filter_by).group(1)
        lo = re.search(r"price:>=([\d.]+)", filter_by)
        hi = re.search(r"price:<([\d.]+)", filter_by)
        hits = [d for d in self.docs if d["gradeKey"] == key
                and (lo is None or (d["price"] is not None and d["price"] >= float(lo.group(1))))
                and (hi is None or (d["price"] is not None and d["price"] < float(hi.group(1))))]
        hits.sort(key=lambda d: (d["price"] is None, d["price"] or 0, d["id"]))
        size = alt_scraper.ALT_PAGE_SIZE
        start = (page - 1) * size
        served = hits[:alt_scraper.INDEX_DEPTH][start:start + size]
        return {"found": len(hits) + self.found_extra, "hits": [{"document": d} for d in served]}


def small_index(monkey):
    """Shrink the index's limits so a few hundred documents exercise the price bands."""
    monkey.update(ALT_PAGE_SIZE=alt_scraper.ALT_PAGE_SIZE, INDEX_DEPTH=alt_scraper.INDEX_DEPTH,
                  GRADE_SLICE_MAX=alt_scraper.GRADE_SLICE_MAX, _universal_page=alt_scraper._universal_page)
    alt_scraper.ALT_PAGE_SIZE, alt_scraper.INDEX_DEPTH, alt_scraper.GRADE_SLICE_MAX = 10, 50, 40


def restore(monkey):
    for k, v in monkey.items():
        setattr(alt_scraper, k, v)


def test_pull_reads_every_band():
    docs = [doc(i, A, "PSA-8", float(10 + i % 97)) for i in range(230)]                    # 230 > INDEX_DEPTH: split
    docs += [doc(300, A, "PSA-8", 55.0, "EXTERNAL_AUCTION", bids=3, expires=1796500000),
             doc(301, B, "PSA-8.5", 120.0, "AUCTION", house="Alt", expires=1796500000, bids=0),
             doc(302, B, "PSA-8.5", 80.0, "AUCTION", house="Alt", expires=1796500000, ended=True),   # ended: left out
             doc(303, None, "PSA-8.5", 70.0)]                                                     # no card: left out
    monkey = {}
    small_index(monkey)
    try:
        alt_scraper._universal_page = fake = FakeIndex(docs)
        rows, stats = alt_scraper.fetch_grade_listings(grades=["8.0", "8.5"])
    finally:
        restore(monkey)
    assert stats["by_grade"] == {"8.0": 231, "8.5": 1} and len(rows) == 232, stats
    assert stats["slices"] >= 6 and stats["requests"] == fake.calls, stats
    assert len({r["alt_listing_id"] for r in rows}) == 232, "every document once"
    auc = next(r for r in rows if r["alt_listing_id"] == "l300")
    assert (auc["listing_type"], auc["current_bid"], auc["bid_count"], auc["buy_it_now_price"], auc["grade"]) == ("AUCTION", 55.0, 3, "", "8.0")
    assert auc["end_date"] == "2026-12-05T19:46:40+00:00", auc["end_date"]
    alt = next(r for r in rows if r["alt_listing_id"] == "l301")
    assert (alt["source"], alt["url"], alt["grade"]) == ("Alt", "https://alt.xyz/itm/live_301", "8.5"), alt
    bin_ = next(r for r in rows if r["alt_listing_id"] == "l0")
    assert (bin_["listing_type"], bin_["buy_it_now_price"], bin_["end_date"], bin_["url"]) == (
        "BUY_IT_NOW", 10.0, "", "https://www.ebay.com/itm/100000000"), bin_
    print("pull: every price band read, rows right")


def test_pull_is_all_or_nothing():
    monkey = {}
    small_index(monkey)
    try:
        # 60 listings at one price: no price band can hold fewer than GRADE_SLICE_MAX of them
        alt_scraper._universal_page = FakeIndex([doc(i, A, "PSA-7", 25.0) for i in range(60)])
        try:
            alt_scraper.fetch_grade_listings(grades=["7.0"])
            raise AssertionError("a band that cannot be split must fail the pull")
        except RuntimeError as e:
            assert "cannot get past" in str(e), e
        # the index counts more than it serves (listings without a price fall outside every band)
        alt_scraper._universal_page = FakeIndex([doc(i, A, "PSA-6", 10.0 + i) for i in range(30)], found_extra=9)
        try:
            alt_scraper.fetch_grade_listings(grades=["6.0"])
            raise AssertionError("a short read must fail the pull")
        except RuntimeError as e:
            assert "index says" in str(e), e
    finally:
        restore(monkey)
    print("pull: fails whole on an unsplittable band or a short read")


def _write(path, cols, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows({c: r.get(c, "") for c in cols} for r in rows)


def _read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def pull_rows(checked_at, extra=()):
    base = [
        {"asset_id": A, "grade": "8.0", "listing_type": "AUCTION", "source": "eBay", "current_bid": "40", "bid_count": "2",
         "end_date": "2026-12-06T01:00:00+00:00", "url": "https://www.ebay.com/itm/200000001"},
        {"asset_id": A, "grade": "8.0", "listing_type": "BUY_IT_NOW", "source": "eBay", "buy_it_now_price": "60",
         "url": "https://www.ebay.com/itm/200000002"},
        {"asset_id": A, "grade": "8.0", "listing_type": "BUY_IT_NOW", "source": "eBay", "buy_it_now_price": "45",   # cheapest,
         "url": "https://www.ebay.com/itm/200000003"},                                                               # but eBay says ended
        {"asset_id": A, "grade": "8.0", "listing_type": "BUY_IT_NOW", "source": "Fanatics Collect", "buy_it_now_price": "75",
         "url": "https://www.fanaticscollect.com/buy-now/0006d0c9-8711-44ef-a5f0-db64956b3132"},                     # Fanatics: gone
        {"asset_id": B, "grade": "6.0", "listing_type": "BUY_IT_NOW", "source": "eBay", "buy_it_now_price": "500",
         "url": "https://www.ebay.com/itm/200000004"},
        {"asset_id": C, "grade": "5.0", "listing_type": "BUY_IT_NOW", "source": "eBay", "buy_it_now_price": "9",
         "url": "https://www.ebay.com/itm/200000005"},
    ]
    return [{**r, "grading_company": "PSA", "checked_at": checked_at} for r in base + list(extra)]


def test_ingest_and_build():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        store, latest, run = d / "history", d / "latest", d / "run"
        for p in (store / "sales", store / "daily", run):
            p.mkdir(parents=True)
        _write(store / "assets.csv", ["asset_id", "card_name"], [{"asset_id": A, "card_name": "a"}, {"asset_id": B, "card_name": "b"}])
        _write(store / "daily" / "2026-12-03.csv", ["asset_id", "pops_by_grade"],
               [{"asset_id": A, "pops_by_grade": "7.0:2 8.0:3 10.0:1"}, {"asset_id": B, "pops_by_grade": ""}])
        _write(store / "ebay_checks.csv", ["item_id", "status", "checked_at", "end_date", "price", "first_dead_at"],
               [{"item_id": "200000003", "status": "ended", "checked_at": "2026-12-02T00:00:00+00:00"}])
        _write(store / "fanatics_checks.csv", ingest.CHECK_COLS,
               [{"listing_id": "0006d0c9-8711-44ef-a5f0-db64956b3132", "status": "gone", "asset_id": A}])

        # before any pull: rows as before, every listing column blank (unknown), no auctions
        all_grades.build_every_card(store, latest, today=date(2026, 12, 3))
        rows = {(r["asset_id"], r["grade"]): r for p in (latest / "grades").glob("*.csv") for r in _read(p)}
        assert sorted(rows) == [(A, "7.0"), (A, "8.0")], sorted(rows)
        assert all(r[c] == "" for r in rows.values() for c in all_grades.EVERY_LIVE_COLS)
        assert _read(latest / all_grades.EVERY_AUCTIONS) == []

        _write(run / "grade_listings.csv", alt_scraper.LIVE_COLS, pull_rows("2026-12-04T03:00:00+00:00"))
        out = ingest.ingest_grade_listings(run / "grade_listings.csv", store, "2026-12-04")
        stored = _read(store / ingest.GRADE_LIVE)
        assert out == {"grade_live_rows": 4, "grade_live_auctions": 1}, out
        bins = {(r["asset_id"], r["grade"]): r["buy_it_now_price"] for r in stored if r["listing_type"] != "AUCTION"}
        assert bins == {(A, "8.0"): "60", (B, "6.0"): "500", (C, "5.0"): "9"}, "cheapest BIN still live per card and grade"
        assert all(r["first_seen"] == "2026-12-04" for r in stored)
        meta = json.loads((store / ingest.GRADE_LIVE_META).read_text())
        assert (meta["checked_at"], meta["listings_in_pull"], meta["bins_dead_skipped"]) == ("2026-12-04T03:00:00+00:00", 6, 2), meta

        all_grades.build_every_card(store, latest, today=date(2026, 12, 3))
        rows = {(r["asset_id"], r["grade"]): r for p in (latest / "grades").glob("*.csv") for r in _read(p)}
        assert sorted(rows) == [(A, "7.0"), (A, "8.0"), (B, "6.0")], "B gets a row for its listing; C (unknown record) none"
        a8, a7, b6 = rows[(A, "8.0")], rows[(A, "7.0")], rows[(B, "6.0")]
        assert (a8["listings_checked_at"], a8["live_auction_count"], a8["next_auction_bid"], a8["next_auction_source"],
                a8["lowest_bin_price"], a8["lowest_bin_first_seen"]) == ("2026-12-04T03:00:00+00:00", "1", "40", "eBay", "60", "2026-12-04"), a8
        assert a8["next_auction_bid_suspect"] == "" and a8["lowest_bin_suspect"] == "", "no clean sale: nothing to judge by"
        assert (a7["listings_checked_at"], a7["live_auction_count"], a7["lowest_bin_price"]) == ("2026-12-04T03:00:00+00:00", "0", ""), \
            "checked by the pull, nothing listed: a real zero"
        assert (b6["pop"], b6["sales_total"], b6["lowest_bin_price"]) == ("", "0", "500"), b6
        auctions = _read(latest / all_grades.EVERY_AUCTIONS)
        assert [(r["asset_id"], r["grade"], r["bid"], r["url"]) for r in auctions] == [(A, "8", "40", "https://www.ebay.com/itm/200000001")]
        man = json.load(open(latest / "grades" / "manifest.json"))
        assert man["columns"] == all_grades.EVERY_COLS + all_grades.EVERY_LIVE_COLS + all_grades.EVERY_CHECK_COLS
        summary = json.load(open(latest / "grades" / "summary.json"))
        assert (summary["listings_checked_at"], summary["rows_with_live_auction"], summary["rows_with_bin_listing"],
                summary["rows_listing_only"], summary["live_auctions"]) == ("2026-12-04T03:00:00+00:00", 1, 2, 1, 1), summary

        # the next pull: the auction is gone, the $60 BIN is still there (keeps its first_seen), a new $55 one undercuts it
        nxt = [r for r in pull_rows("2026-12-05T03:00:00+00:00") if r["listing_type"] != "AUCTION"]
        nxt.append({"asset_id": A, "grade": "8.0", "grading_company": "PSA", "listing_type": "BUY_IT_NOW", "source": "eBay",
                    "buy_it_now_price": "55", "url": "https://www.ebay.com/itm/200000009", "checked_at": "2026-12-05T03:00:00+00:00"})
        _write(run / "grade_listings.csv", alt_scraper.LIVE_COLS, nxt)
        ingest.ingest_grade_listings(run / "grade_listings.csv", store, "2026-12-05")
        stored = {(r["asset_id"], r["grade"], r["url"]): r for r in _read(store / ingest.GRADE_LIVE)}
        assert not any(r["listing_type"] == "AUCTION" for r in stored.values()), "the pull is the whole picture: ended auctions go"
        assert stored[(A, "8.0", "https://www.ebay.com/itm/200000009")]["first_seen"] == "2026-12-05"
        assert stored[(B, "6.0", "https://www.ebay.com/itm/200000004")]["first_seen"] == "2026-12-04", "a re-seen listing keeps its age"
        all_grades.build_every_card(store, latest, today=date(2026, 12, 3))
        rows = {(r["asset_id"], r["grade"]): r for p in (latest / "grades").glob("*.csv") for r in _read(p)}
        assert (rows[(A, "8.0")]["live_auction_count"], rows[(A, "8.0")]["lowest_bin_price"]) == ("0", "55")
    print("ingest + build_every_card: listing columns, listing-only rows, live_auctions_grades.csv ok")


if __name__ == "__main__":
    test_pull_reads_every_band()
    test_pull_is_all_or_nothing()
    test_ingest_and_build()
    print("all grade-listings checks passed")
