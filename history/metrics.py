#!/usr/bin/env python3
"""Build latest/ from the history store: the file PokeSniper's server reads.

    python3 history/metrics.py                 # writes latest/cards.csv, latest/series/<xx>.csv, latest/summary.json
                                               # (reads history/assets.csv, daily/, sales/, live_listings.csv)

latest/cards.csv has every column the scraper's own cards.csv has (so the
server keeps working unchanged), one row per asset using each asset's newest
daily numbers, plus the derived columns below. Every derived column is blank
when the history can't support it honestly — the server renders blank as "—",
never as 0.

  mirror copies        = a PWCC lot listed under both fanaticscollect.com and
                         pwccmarketplace.com (same asset, date, price) counts
                         once, everywhere below including recent_sales/.
  Buy Now copies       = a Fanatics Collect Buy Now listing alt.xyz recorded twice
                         on one day at one price (Dec 2025 - Apr 2026): when a
                         copy is NOT_PAID / RELISTED the "ok" copy goes too (the
                         sale did not complete); when both are "ok" one stays.
                         Everywhere below, like mirror copies (2026-12-01,
                         drop_buy_now_twins).
  outlier sales       = alt.xyz already flags RELISTED / NOT_PAID rows (kept
                         out here via skipped_reason). On top of that, a sale
                         below 1/4x or above 6x the running median of the
                         card's last 12 accepted sales (past year) is held
                         back unless confirmed — two consecutive high sales
                         confirm a jump, five consecutive low sales a drop,
                         counting repeat sales of one listing URL once —
                         so a "$2,100 PSA 10 1st Edition Charizard" between
                         $300k+ sales is dropped but a card that really
                         tripled is not (see drop_outliers).
                         Everything below is computed from the clean sales only,
                         except that the change columns also count held-back
                         HIGH sales (see price_chg_30d_pct).
  clean_last_sale_*    = the newest clean sale (price/date/source); the volume
                         columns and every price level are built from clean
                         sales only.
                         outliers_excluded says how many rows the filter
                         dropped for the card.
  last_sale_unconfirmed = 1 when the literal newest sale (last_sale_*) is one
                         the filter is holding back, i.e. it differs from the
                         clean newest sale. The app shows the literal newest
                         sale and marks it unconfirmed (Sid, 2026-09-18).
  latest/recent_sales/<xx>.csv = the last RECENT_N sales per asset, newest
                         first, INCLUDING ones alt.xyz flags (status column:
                         ok / RELISTED / NOT_PAID / PENDING …) and ones the
                         outlier filter holds back (outlier = 1), with the
                         sale URL — so a user can eyeball a suspicious price
                         (eBay item links carry ?nordt=true so the ended listing
                         shows, not eBay's catalog page; 2026-11-23).
  ref price at a date  = median of the up-to-3 most recent clean PSA 10 sales
                         on or before that date, looking back at most 180 days.
  price_chg_30d_pct    = ref(today) vs ref(today-30d), only when both exist AND
                         at least one sale happened in the last 30 days (a
                         window with no sales has no new information, so it is
                         blank rather than a misleading 0%). Same for 90d / 1y.
                         Since 2026-10-01 these refs are taken over the clean
                         sales PLUS the sales the filter still holds back on the
                         HIGH side: measured over the past year, a held-back high
                         newest sale was later shown real 81% of the time (90%
                         on cards up to 2013, eBay 80%, major auction houses
                         86%), a held-back low one 17% (4%). Leaving them out
                         left the cards that moved out of every category's
                         median %: 452 cards with a held-back sale in the last
                         30 days had a blank 30-day change. Held-back LOW sales
                         stay out. Because the ref is a median of 3, one held
                         sale moves a card only part of the way; a second sale
                         at the new level confirms the move and moves it fully.
  chg_held_windows     = the windows (30d 60d 90d 180d 1y, space-separated)
                         whose price_chg differs from the clean-only figure, i.e.
                         rests on a held-back high sale; blank for most cards.
                         mkt_cap_chg_30d_pct follows the 30d one.
  volume_30d/90d/1y    = number of clean PSA 10 sales in the window.
  pop_30d_ago          = PSA 10 population from the newest daily file at least
                         30 days old that has this asset; blank until the
                         daily series is that old.
  pop_chg_30d          = pop_at_grade - pop_30d_ago.
  mkt_cap_chg_30d_pct  = (ref_now x pop_now) vs (ref_30d x pop_30d_ago), refs as
                         in price_chg_30d_pct (held-back highs counted); needs
                         pop history, so blank for the first 30 days.
  median_last_3        = ref(today) over clean sales only: the card's price level
                         (the change columns differ from it only where
                         chg_held_windows is set).
  sales_first_date, sales_total, history_days: how much history stands behind
                         the row.

PSA 9 (2026-09-22; the idea to test: PSA 9s lag a PSA 10 pump by weeks):
  pop_at_grade_9       = PSA 9 population, from every run (same pop response).
  psa9_scraped_date    = newest run that pulled this card's PSA 9 sales
                         (--also-grade 9; the nightly scope only). Blank = PSA 9
                         sales not collected, so every psa9_* sale column is
                         blank too; psa9_sales_total = 0 means none sold.
  psa9_last_sale_*, psa9_clean_last_sale_price, psa9_last_sale_unconfirmed,
  psa9_median_last_3, psa9_volume_30d, psa9_price_chg_30d_pct, psa9_sales_total
                       = the PSA 10 definitions above, applied to PSA 9 sales
                         (same mirror rule, same outlier filter).
  psa9_to_psa10_ratio  = psa9_median_last_3 / median_last_3.
  latest/recent_sales_psa9/<xx>.csv = recent_sales/ for PSA 9, same columns.
  psa9_price_chg_60d/90d/180d/1y_pct, psa9_volume_60d/90d/180d/1y, psa9_cap_price,
  psa9_cap_price_30d/60d/90d/180d/1y_ago, psa9_chg_held_windows   (2026-10-17, the
                         last columns of cards.csv)
                       = the PSA 10 window columns (price_chg_*, volume_*, cap_price,
                         cap_price_*_ago, chg_held_windows below) applied to the PSA
                         9 sales by the same functions, so the app's PSA 9 view can
                         show a 2-, 3-, 6- or 12-month window and a PSA 9 market
                         cap instead of being stuck at one month on the PSA 10 cap.
                         Blank under the same rule as the other psa9_* sale columns
                         (not collected). psa9_price_chg_30d_pct counts the held-back
                         high PSA 9 sales since the same date, like its PSA 10 twin
                         (it was clean-only before; psa9_chg_held_windows says when
                         the 30d figure rests on one).

Full clean sale history (2026-09-29), for PokeSniper's lib/salesHistory.js
(the Arbitrage pill's period-matched PSA 9 baseline), which until now read the
store's history/sales/ (~950 MB) and re-downloaded most of it every night:
  latest/clean_sales/<YYYY-MM>.csv = every clean PSA 10 and PSA 9 sale of that
                         month (after the mirror rule and the outlier filter,
                         exactly the sales the columns above are built from),
                         one line per card and grade:
                           asset_id,grade,sales    e.g.  ab12...,9,3:410 3:415 28:399.5
                         sales = space-separated day-of-month:price, ascending.
                         ~70 MB for all months (~32 MB gzipped) against ~950 MB
                         of store: only the columns the app reads, clean sales
                         only. Most months still change on most nights (2026-09-29:
                         68 of 92): ~90 cards a night enter or leave the feed with
                         their whole history, so a reader re-fetches most of it
                         each time -- ~32 MB instead of ~300 MB gzipped.
  latest/clean_sales/manifest.json = {"months": {"YYYY-MM": {"sha256", "bytes",
                         "sales"}}} over those files; sha256 of the file's bytes.
                         Deterministic (no timestamp), so it changes only when a
                         month does: a reader keeps its copies and fetches just
                         the months whose sha256 moved, and can check a download
                         against it (raw GitHub caches ~5 minutes, so a file can
                         briefly lag the manifest).

Live listings (2026-09-24), from history/live_listings.csv — what is for sale
right now at PSA 10, as alt.xyz mirrors it: eBay mostly, then Fanatics Collect
(including its weekly lots), CardHobby, Pristine Auction and some Goldin. A
snapshot from the card's last check, NOT live: the app must compare the end
times with its own clock.
  listings_checked_at  = UTC time of the newest successful check of this card's
                         listings (the nightly, or a listings refresh between
                         nightlies for cards with a running auction, 2026-10-03);
                         blank = never checked (or every check failed),
                         so every live column is blank = unknown (not "nothing
                         listed"). The share of cards with anything listed
                         tracks PSA 10 pop (pop 1000+: ~99%; pop 1-2: ~10%;
                         pop 0: ~1%), so most low-pop cards are a real "checked,
                         nothing listed". Auctions are pruned once they end; a
                         Buy It Now is dropped after 7 days without alt.xyz
                         showing it again (ingest.py) — but alt.xyz re-serves
                         ended BINs indefinitely, so a BIN link means "was
                         listed at", not "is for sale".
  live_auction_count   = auctions running at that check.
  next_auction_end, next_auction_bid, next_auction_bid_count,
  next_auction_source, next_auction_url
                       = the auction ending soonest (UTC end time). The bid is
                         the high bid at the check, or the opening price when
                         the bid count is 0 — never a price for the card: bids
                         jump in the last minutes (Sid's spec, Rule 1b).
  last_auction_end     = the latest end among those auctions: while it is in
                         the future at least one auction may still be running.
  lowest_bin_price, lowest_bin_source, lowest_bin_url
                       = the cheapest Buy It Now listing at that check (the
                         spec's lowestListingPrice). A BIN listing can sell or
                         be pulled between checks; nothing marks that.
  psa9_listings_checked_at, psa9_live_auction_count, psa9_next_auction_*,
  psa9_last_auction_end, psa9_lowest_bin_*
                       = the same eleven columns for PSA 9 listings, from the
                         card's PSA 9 rows in live_listings.csv and the
                         psa9_listings_checked_at the scraper writes with
                         --also-listings (set whenever that request succeeded,
                         blank when it failed or the card has no PSA 9 copies).
                         Off until the nightly switches it on
                         (NIGHTLY_ALSO_LISTINGS=1), so all blank until then;
                         once on, blank still = never checked at PSA 9, and a
                         count of 0 = checked, nothing running.
  alt.xyz's own listings (source "Alt", 2026-10-06): its weekly auctions and
  fixed-price marketplace, from one bulk pull of every card (ingest.py
  ingest_alt), counted in the columns above like any other site. A card with
  no per-card check at a grade but with Alt listings there takes the Alt
  pull's time as its check time (live_check_time), so its counts then cover
  Alt only; a card with neither stays blank. Fanatics Collect's Buy Nows read
  from its own marketplace (live_listings.csv via "fanatics", 2026-10-15,
  ingest_fanatics) are treated the same way: source stays "Fanatics Collect".

Listing age and suspect bids (2026-10-03), the last four columns of cards.csv
(Sid: "Buy now / Live data is sometimes still inaccurate"). alt.xyz re-serves
ended eBay Buy It Nows for months and its listing record carries no date or
status, so the feed's own first sighting is the only age there is; and a
running auction can carry a bid that is not for this card (a $120k bid on a
$2.6k Dragonite: a mislabeled lot, the same fault as mislabeled sales).
  lowest_bin_first_seen
                       = the run day the feed first recorded the lowest_bin_url
                         listing for this card and grade (history/
                         live_listings.csv first_seen; rows from before
                         2026-10-03 backfilled from the file's git history, so
                         the earliest possible value is 2026-09-25). The longer
                         ago, the more likely the BIN has ended: the app can
                         grey out or hide old ones. Blank = no BIN, or unknown.
  next_auction_bid_suspect
                       = 1 when next_auction_bid (high bid, or opening price at
                         0 bids) is above SUSPECT_BID_MULT x median_last_3, the
                         card's clean reference; 0 = checked against the
                         reference and not out of line; blank = no auction, or
                         no clean reference to judge by. A 1 means "do not show
                         this bid as the card's price", not "fake": a real
                         re-pricing looks the same until a sale confirms it.
  psa9_lowest_bin_first_seen, psa9_next_auction_bid_suspect
                       = the same two for the PSA 9 listing columns, judged
                         against psa9_median_last_3.

latest/live_auctions.csv (2026-11-02, Sid: a "LIVE xN" pill that lists and
links every auction, not only the soonest): one row per running auction, PSA 10
and PSA 9, every card in cards.csv, from the same rows and check times as the
live columns above. So a card-grade's rows are exactly its live_auction_count,
and its soonest row is its next_auction_*. A snapshot like those columns: the
app compares end with its own clock. Sorted by asset_id, grade (10 first), end.
  asset_id, grade      = the card ("10" / "9").
  source, end, bid, bid_count, url
                       = as next_auction_source / _end (UTC) / _bid / _bid_count
                         / _url, for this auction.
  bid_suspect          = next_auction_bid_suspect's rule on this auction's bid:
                         1 above SUSPECT_BID_MULT x median_last_3 (PSA 9:
                         psa9_median_last_3), 0 judged and fine, blank = no
                         clean reference.
  first_seen           = the run day the feed first recorded this auction.
  checked_at           = UTC time this auction was last seen (its own check,
                         which can be newer than the card's listings_checked_at
                         when a bulk pull saw it).

eBay verification (2026-10-06), the last two columns of cards.csv. history/
ebay_verify.py asks eBay's own Browse API, within its 5,000-a-day budget, whether
the feed's eBay Buy It Nows are still live: the cards from 2013 or before first,
oldest listings first, each re-asked every 7 days. Listings eBay says have ended are
removed from history/live_listings.csv and never picked again, so lowest_bin_* then
shows the card's next cheapest live BIN, or blank.
  lowest_bin_verified_at, psa9_lowest_bin_verified_at
                       = when eBay last confirmed the lowest_bin_url listing is
                         live (UTC); blank = not an eBay listing, or not asked
                         yet (not "dead": dead ones are gone from the row).

Suspect Buy It Nows (2026-10-09), the last four columns of cards.csv. A seller can list
at any price: Fanatics Collect had the 2009 Arceus LV.X DP53 PSA 9 at $100,000 against
a $359 last clean sale, eBay the DP Giratina LV.X DP38 PSA 9 at $249,999.99 against
$3,500. Those are real, live listings (so the eBay check keeps them), not prices.
  lowest_bin_suspect   = 1 when lowest_bin_price is above SUSPECT_BID_MULT x the
                         card's cap_price (median_last_3, else the newest clean
                         sale of any age: joke asks sit on cards that rarely
                         sell, which have no sale in the median's window), or
                         (2026-11-24) below SUSPECT_ASK_LOW x it, the sales' own
                         low band: a cheap ask is mostly another item matched to
                         the card (Sid 11-05: a Merlin tattoo sticker as the
                         $22,800 Black Star Venusaur #13 at $369); 0 = judged and
                         not out of line; blank = no BIN, or no clean sale ever
                         to judge by. A 1 means "do not show this ask as what
                         the card costs", not "fake listing": on the low side it
                         can be a real bargain, so worth a look, not a price.
  psa9_lowest_bin_suspect
                       = the same for psa9_lowest_bin_price, against the PSA 9
                         clean sales.
  lowest_bin_ref_date, psa9_lowest_bin_ref_date (2026-10-10)
                       = the date of the clean sale the matching flag was judged
                         against: the newest clean sale at that grade on or
                         before the data date, i.e. the newest of the three
                         behind median_last_3, or the any-age fallback itself
                         (for PSA 10 this is clean_last_sale_date). Filled
                         exactly when the flag is 0 or 1, blank when it is
                         blank. Sid: on a rarely traded card that sale can be
                         old (the Arceus LV.X DP53 PSA 9 flag rests on a
                         2025-05-01 sale), so the app can show or discount a
                         flag by the age of what it rests on. A date, not a day
                         count: Sid's server syncs every 6 h and a count would
                         drift between syncs.

Market cap inputs (2026-09-28), the last columns of cards.csv before chg_held_windows:
  price_chg_60d_pct, price_chg_180d_pct, volume_60d, volume_180d
                       = the price_chg / volume rules above for 60 and 180
                         days, so the app's 2m and 6m windows are measured,
                         not interpolated.
  cap_price            = what the card counts at in a market cap today:
                         median_last_3, else the newest clean sale of any age.
                         Never an unconfirmed sale. Blank = no clean sale ever.
  cap_price_30d_ago, _60d_ago, _90d_ago, _180d_ago, _1y_ago
                       = the same price as of that many days before today
                         (blank = no clean sale yet by then). A group's market
                         cap change over a window is
                         sum(cap_price x pop) / sum(cap_price_N_ago x pop) - 1
                         over its cards that have both: a card that didn't
                         sell counts as unchanged, and one card's % can't be
                         weighted by its own jump. Pop is today's for every
                         window until the daily files are that old (pop_30d_ago
                         from 2026-10-11); history/coverage.py does this per
                         character.

Held-back pivot (2026-10-18, Sid's 10-17 ask), the last four columns of cards.csv. One flag
used to cover two things: a real-looking sale on a rarely traded card that only lacks a
second sale, and a sale that may not have completed (another item, unpaid, relisted).
Measured 10-16/17 (handoff/2026-10-16-heldback-rule-options.md and
2026-10-17-heldback-pivot-design.md): a held-back HIGH on a card the filter judged in its
stale or thin band (fewer than 4 clean sales in the year before the sale) was later shown
real 90% of the time, on a liquid card (normal band) 31%, a held LOW 17%. alt.xyz's own
status flags are the only completion signal there is: a settled sale is flagged NOT_PAID a
median 8 days after the sale (all within 30) or RELISTED a median 14 days (90% within 31,
all within 44); 1.6% of settled sales flip at all, 10% of far-out sales on liquid cards,
0 of 1,092 major-house auction lots (the flags are eBay's own states). No existing column
changes meaning: the app already shows the literal newest sale as the price and cap_price
never takes an unconfirmed sale, so these are flags, not prices.
  last_sale_single     = 1 when last_sale_unconfirmed is 1 AND the newest sale is held on
                         the HIGH side with the filter in its stale or thin band at that
                         sale: one real-looking sale on a rarely traded card, waiting for a
                         second (the app's "≈"). 0 = unconfirmed for another reason (a high
                         on a liquid card's band, or a held low: the app's "held back").
                         Blank = the newest sale is not held, or no sale.
                         last_sale_unconfirmed keeps its meaning (the union); this splits it.
  last_sale_status     = the state of the NEWEST sale alt.xyz lists for the card, any
                         status: completed (it is the sale in last_sale_*), pending (PENDING
                         or PAYMENT_INITIATED: ended, payment not settled), unpaid
                         (NOT_PAID), relisted (RELISTED). When not completed, last_sale_* is
                         the newest completed sale before it and the newer sale is the first
                         row of recent_sales/ with its price and date. A not-completed sale
                         dated on the shown sale's day wins the tie. Blank = no sale on
                         record, or only statuses this list does not know.
  psa9_last_sale_single, psa9_last_sale_status
                       = the same two over the PSA 9 sales (blank when PSA 9 sales were not
                         collected, like every psa9_* sale column).

Sale completion checks (2026-10-20, Sid's "Samay Work" list), appended after those four:
  last_sale_newer_price, last_sale_newer_date
                       = the newer, not-completed sale behind a last_sale_status of pending /
                         unpaid / relisted: its price and date (the highest-priced one when
                         several share the newest day). Blank when the status is completed or
                         blank. So the row carries the pending sale, not only the dropdown.
                         A not-completed sale the filter would hold back LOW is another item
                         and is skipped (2026-10-22, newest_listed).
  psa9_last_sale_newer_price, psa9_last_sale_newer_date = the same over the PSA 9 sales.
  last_sale_title_check = what eBay's own record of the sold item says about the sale in
                         last_sale_* (history/sale_title_check.py asks eBay for the title of
                         the newest sale whenever it is held back and is an eBay item): ok (the
                         title names this card at this grade, by the watchlist sweep's strict
                         rule), mismatch (the title contradicts the card: another grade, number
                         or printed total, a 1st Edition / Shadowless the card is not or lacks,
                         a lot / autograph / other language / reprint word, a year over a year
                         off, or no word of the card's subject: alt.xyz attached another item's
                         sale to this card), unclear (too vague to judge either way),
                         unavailable (eBay no longer serves the item: it forgets sold items
                         after ~90 days). Blank = not an eBay sale, or not asked yet. The
                         answer is kept once given (a sold item's title never changes), so it
                         stays on the sale after a second sale confirms it. A flag, not a price:
                         no number moves on it.
  psa9_last_sale_title_check = the same over the PSA 9 sale in psa9_last_sale_*.
  REMOVED              = a sale alt.xyz no longer lists at all (history/ingest.py marks it when
                         a run fetched the card's complete sale list and the record is gone;
                         before 2026-10-20 the store kept it as settled and the card showed an
                         older price with "held back"). Out of every number like NOT_PAID, not
                         a state of a listed sale (last_sale_status looks past it), carried in
                         recent_sales/ with status REMOVED so the dropdown can show it.
  FLAGGED              = a sale Sid flagged as bad in PokeSniper (wrong card, lot, shill or unpaid;
                         history/flagged_sales.py, 2026-10-28): treated exactly like REMOVED (out
                         of every number, never the newest listed sale), carried in recent_sales/
                         with status FLAGGED. Matched on asset, grade, day, price to the cent and
                         URL when both have one; the store itself keeps alt.xyz's own status.

"today" is the data date (the newest daily file), not the wall clock, so
rebuilding latest/ from the same history always gives the same file.
"""
import csv
import hashlib
import json
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ingest import utc_iso, when   # noqa: E402  (the store's UTC time form; CardHobby ends arrive as -04:00)
from ebay_verify import item_id as ebay_item_id   # noqa: E402  (the eBay item id in a sale URL, for the title check)
from ebay_verify import sale_link   # noqa: E402  (eBay sale links get ?nordt=true in latest/, 2026-11-23)
import flagged_sales   # noqa: E402  (Sid's flagged sales, 2026-10-28)
import title_grade   # noqa: E402  (an eBay sale whose URL slug names another PSA grade, 2026-12-05)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LATEST = ROOT / "latest"

# Same column order the scraper writes, so latest/cards.csv is a drop-in.
CARD_COLS = ["input", "asset_id", "card_name", "alt_url", "alt_public_url", "year", "set", "card_number", "subject", "variety",
             "grading_company", "grade", "pop_at_grade", "company_total_pop", "index_total_pop", "index_transaction_count", "num_sales",
             "last_sale_price", "last_sale_date", "last_sale_source", "avg_last_3_sales",
             "highest_sale", "lowest_sale", "scraped_at",
             "listing_source", "listing_grade", "listing_grading_company", "listing_price", "listing_url"]
DERIVED_COLS = ["clean_last_sale_price", "clean_last_sale_date", "clean_last_sale_source", "outliers_excluded", "last_sale_unconfirmed",
                "price_chg_30d_pct", "price_chg_90d_pct", "price_chg_1y_pct", "mkt_cap_chg_30d_pct",
                "volume_30d", "volume_90d", "volume_1y", "pop_30d_ago", "pop_chg_30d",
                "median_last_3", "sales_first_date", "sales_total", "history_days"]
SERIES_COLS = ["asset_id", "week_start", "n_sales", "median_price", "low", "high"]
RECENT_COLS = ["asset_id", "date", "price", "source", "sale_type", "status", "outlier", "outlier_side", "url"]   # outlier_side 2026-12-05
RECENT_N = 10
CLEAN_SALES_COLS = ["asset_id", "grade", "sales"]

LOOKBACK_DAYS = 180
DROPPED_AFTER_DAYS = 14   # a record not seen in any daily file for longer leaves cards.csv (2026-10-21): two missed Sundays
OUTLIER_LOW, OUTLIER_HIGH = 0.25, 6.0          # band around the running reference (asymmetric: junk is mostly low)
OUTLIER_REF, OUTLIER_MIN_ACCEPTED = 12, 4       # reference = median of the last 12 accepted sales, needs 4
OUTLIER_RESET_RUN_LOW, OUTLIER_RESET_RUN_HIGH = 5, 2   # consecutive same-side rejections that confirm a real move
OUTLIER_REF_MAX_AGE = timedelta(days=365)      # a reference older than this says nothing about today
OUTLIER_STALE_MIN = 3                          # with fewer than OUTLIER_MIN_ACCEPTED same-year sales, fall back to the last
OUTLIER_STALE_LOW, OUTLIER_STALE_HIGH = 0.1, 10.0   # OUTLIER_REF accepted sales of any age, with this wider band (2026-09-21)
OUTLIER_CONTINUATION = 2.0                     # a sale within this factor of the LAST accepted sale is never an outlier
OUTLIER_THIN_RUN = 2                           # 1-2 accepted sales ever: the stale band, and 2 listings confirm either side (2026-09-28)
WINDOWS = {"30d": 30, "90d": 90, "1y": 365}
EXTRA_WINDOWS = {"60d": 60, "180d": 180}        # measured 2m / 6m changes (2026-09-28), appended at the end of cards.csv
CAP_WINDOWS = {"30d": 30, "60d": 60, "90d": 90, "180d": 180, "1y": 365}
MIRROR_HOSTS = {"fanaticscollect.com", "pwccmarketplace.com"}   # one PWCC lot, two URLs (2026-09-22)
GRADES = ("10.0", "9.0")   # PSA 9 sales exist only for cards scraped with --also-grade 9
PSA9_COLS = ["pop_at_grade_9", "psa9_scraped_date", "psa9_last_sale_price", "psa9_last_sale_date", "psa9_last_sale_source",
             "psa9_clean_last_sale_price", "psa9_last_sale_unconfirmed", "psa9_median_last_3", "psa9_volume_30d",
             "psa9_price_chg_30d_pct", "psa9_sales_total", "psa9_to_psa10_ratio"]
LIVE_COLS = ["listings_checked_at", "live_auction_count", "next_auction_end", "next_auction_bid", "next_auction_bid_count",
             "next_auction_source", "next_auction_url", "last_auction_end", "lowest_bin_price", "lowest_bin_source", "lowest_bin_url"]
PSA9_LIVE_COLS = ["psa9_" + c for c in LIVE_COLS]   # the same eleven for PSA 9 listings
CAP_COLS = ([f"price_chg_{w}_pct" for w in EXTRA_WINDOWS] + [f"volume_{w}" for w in EXTRA_WINDOWS] + ["cap_price"]
            + [f"cap_price_{w}_ago" for w in CAP_WINDOWS])   # 2026-09-28
HELD_COLS = ["chg_held_windows"]   # 2026-10-01
# 2026-10-03, the very end of cards.csv: how long the cheapest BIN has been listed, and
# whether the next auction's bid is out of line with the card's price (see the module doc)
LISTING_AGE_COLS = ["lowest_bin_first_seen", "next_auction_bid_suspect",
                    "psa9_lowest_bin_first_seen", "psa9_next_auction_bid_suspect"]
SUSPECT_BID_MULT = OUTLIER_HIGH   # a bid above this x the clean reference is flagged, same band as a sale
SUSPECT_ASK_LOW = OUTLIER_LOW     # 2026-11-24: a Buy It Now under this x the reference is flagged too (sales' low band)
# 2026-11-02: latest/live_auctions.csv, every running auction per card and grade (see the module doc)
LIVE_AUCTIONS_COLS = ["asset_id", "grade", "source", "end", "bid", "bid_count", "url", "bid_suspect", "first_seen", "checked_at"]
LIVE_CHECK_COLS = {"10.0": "listings_checked_at", "9.0": "psa9_listings_checked_at"}   # grade -> daily column with its check time
# 2026-10-06, the very end of cards.csv: when eBay last confirmed the lowest BIN is still live
EBAY_COLS = ["lowest_bin_verified_at", "psa9_lowest_bin_verified_at"]
# 2026-10-09, the very end of cards.csv: whether the lowest BIN's ask is out of line with the card's price
BIN_SUSPECT_COLS = ["lowest_bin_suspect", "psa9_lowest_bin_suspect"]
# 2026-10-10: the date of the clean sale each lowest_bin_suspect was judged against
BIN_REF_DATE_COLS = ["lowest_bin_ref_date", "psa9_lowest_bin_ref_date"]
# 2026-10-17, the very end of cards.csv: the PSA 10 window columns for PSA 9 (see the module doc), built by the
# same functions (change_since, count_in, cap_price) over the PSA 9 sales; psa9_volume_30d / psa9_price_chg_30d_pct
# stay where they are in PSA9_COLS
PSA9_WINDOW_COLS = ([f"psa9_price_chg_{w}_pct" for w in ("60d", "90d", "180d", "1y")]
                    + [f"psa9_volume_{w}" for w in ("60d", "90d", "180d", "1y")]
                    + ["psa9_cap_price"] + [f"psa9_cap_price_{w}_ago" for w in CAP_WINDOWS] + ["psa9_chg_held_windows"])
SINGLE_COLS = ["last_sale_single", "psa9_last_sale_single", "last_sale_status", "psa9_last_sale_status"]   # 2026-10-18, the last columns
SALE_STATUS = {"ok": "completed", "PENDING": "pending", "PAYMENT_INITIATED": "pending", "NOT_PAID": "unpaid", "RELISTED": "relisted"}
NOT_COMPLETED = ("PENDING", "PAYMENT_INITIATED", "NOT_PAID", "RELISTED")   # same-day tie order: the state the user most needs first
NOT_LISTED = ("REMOVED", flagged_sales.FLAGGED, title_grade.WRONG_GRADE)   # ingest's mark for a sale alt.xyz dropped outright: not listed, so never the newest listed sale (2026-10-20); a sale Sid flagged, the same (2026-10-28); an eBay sale titled another PSA grade, the same (2026-12-05)
NEWER_COLS = ["last_sale_newer_price", "last_sale_newer_date", "psa9_last_sale_newer_price", "psa9_last_sale_newer_date"]   # 2026-10-20
TITLE_COLS = ["last_sale_title_check", "psa9_last_sale_title_check"]   # 2026-10-20, the last columns
TITLE_CHECKS = "sale_title_checks.csv"   # history/sale_title_check.py's answers: (item_id, asset_id, grade) -> status
TITLE_STATUSES = ("ok", "mismatch", "unclear", "unavailable")


def d(s):
    return date.fromisoformat(s[:10])


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_daily(store):
    """{date: {asset_id: row}} for every daily file, plus the sorted date list."""
    files = sorted((store / "daily").glob("*.csv"))
    if not files:
        sys.exit("no history/daily/*.csv yet — run history/ingest.py first")
    daily = {}
    for p in files:
        daily[p.stem] = {r["asset_id"]: r for r in read_csv(p)}
    return daily, sorted(daily)


def url_host(url):
    h = urlparse(url).hostname or ""
    return h[4:] if h.startswith("www.") else h


def drop_mirror_copies(rows):
    """alt.xyz records each PWCC Weekly Auctions lot twice, once under
    fanaticscollect.com and once under pwccmarketplace.com: same asset, date
    and price, different URL, so the URL dedup in ingest.py keeps both. Left
    in, the copy confirms its own original in drop_outliers (Legendary
    Collection Articuno RH: one $204,000 lot read as a confirmed +1,260%).
    Within each (date, price) the two hosts describe the same sales, so keep
    whichever host has more rows (several copies of a card can sell in one
    auction at one price) and drop the other's. rows: (date, price, ..., url)
    tuples with url last. Returns (kept, n_dropped)."""
    groups = defaultdict(lambda: defaultdict(list))
    for i, r in enumerate(rows):
        h = url_host(r[-1])
        if h in MIRROR_HOSTS:
            groups[(r[0], r[1])][h].append(i)
    drop = set()
    for by_host in groups.values():
        if len(by_host) < 2:
            continue
        fan, pwcc = by_host["fanaticscollect.com"], by_host["pwccmarketplace.com"]
        drop.update(pwcc if len(fan) >= len(pwcc) else fan)
    return [r for i, r in enumerate(rows) if i not in drop], len(drop)


BUY_NOW_UNPAID = ("NOT_PAID", "RELISTED")   # a not-paid copy of a Buy Now sale makes its "ok" twin a copy too (2026-12-01)


def is_fanatics_buy_now(url):
    """A Fanatics Collect Buy Now listing URL (fanaticscollect.com/buy-now/<id>): one slab per listing."""
    p = urlparse(url)
    return (p.hostname or "").removeprefix("www.") == "fanaticscollect.com" and p.path.startswith("/buy-now/")


def drop_buy_now_twins(rows):
    """alt.xyz recorded many Fanatics Collect Buy Now sales twice from Dec 2025 to early Apr 2026: the same
    listing URL, day and price under two transaction ids (PR #1, 2026-11-25). A Buy Now listing is one
    slab, so such a group is one sale. When one copy is NOT_PAID (or RELISTED) the sale did not complete
    and the "ok" copies go (~1,050 PSA 10 / 9 sales, up to $100,000; none outside that window); when every copy is "ok" one
    stays (~315, all but one in Dec 2025 - Feb 2026). Copies on different days or at different prices
    stay: those can be a real resale. rows: clean_grade's (date, price, source, sale_type, status, url).
    Returns (kept, n_unpaid_twins, n_duplicates)."""
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        if is_fanatics_buy_now(r[-1]):
            groups[(r[0], r[1], r[-1])].append(i)
    drop, unpaid, dupes = set(), 0, 0
    for idx in groups.values():
        ok = [i for i in idx if rows[i][4] == "ok"]
        if not ok or len(idx) < 2:
            continue
        if any(rows[i][4] in BUY_NOW_UNPAID for i in idx):
            drop.update(ok)
            unpaid += len(ok)
        elif len(ok) > 1:
            drop.update(ok[1:])
            dupes += len(ok) - 1
    if not drop:
        return rows, 0, 0
    return [r for i, r in enumerate(rows) if i not in drop], unpaid, dupes


def load_sales(store):
    """{grade: (by_asset, n, outliers, raw, held_high, single_high)} for each of GRADES, one
    pass over the history. by_asset = {asset_id: [(date, price, source), ...] ascending}
    with skipped sales (alt.xyz's own outlier/bad-data flag), PWCC mirror
    copies and outliers excluded; raw = every sale incl. flagged ones as
    (date, price, source, sale_type, status, url), mirror copies excluded;
    held_high = {asset_id: [(date, price, source), ...]} the sales the outlier
    filter still holds back on the high side (drop_outliers); single_high =
    {asset_id: {(date, price), ...}} the subset of those at which the filter was in
    its stale or thin band (last_sale_single, 2026-10-18). A sale Sid flagged (history/flagged_sales.csv)
    gets the status FLAGGED (2026-10-28). An eBay sale whose URL slug names one other PSA grade gets the
    status WRONG_GRADE (history/title_grade.py, 2026-12-05); a REMOVED sale keeps that mark."""
    raw = {g: defaultdict(list) for g in GRADES}
    flags, hit = flagged_sales.load(store), set()
    for p in sorted((store / "sales").glob("*.csv")):
        with open(p, newline="", encoding="utf-8") as f:
            for s in csv.DictReader(f):
                if s.get("grading_company") != "PSA" or s.get("grade") not in raw:
                    continue
                try:
                    price = float(s["price"])
                except (TypeError, ValueError):
                    continue
                if price <= 0:
                    continue
                status = s.get("skipped_reason") or "ok"
                f = flags and flagged_sales.match(flags, s["asset_id"], s["grade"], s["date"], price, s.get("url") or "")
                if f:
                    status = flagged_sales.FLAGGED
                    hit.add((s["asset_id"], s["grade"], f))
                elif status != "REMOVED" and title_grade.wrong_grade(s.get("url"), s["grade"]):
                    status = title_grade.WRONG_GRADE
                raw[s["grade"]][s["asset_id"]].append((d(s["date"]), price, s.get("source") or "", s.get("sale_type") or "", status, s.get("url") or ""))
    if flags:
        print(f"  flagged sales: {len(hit)} of {flagged_sales.n_flags(flags)} flag(s) matched a stored PSA 10 / 9 sale", file=sys.stderr)
    return {g: clean_grade(g, raw[g]) for g in GRADES}


def clean_grade(grade, raw):
    by_asset = defaultdict(list)
    n = mirrors = twins = dupes = 0
    for aid in list(raw):
        raw[aid], dropped = drop_mirror_copies(raw[aid])
        mirrors += dropped
        raw[aid], t, dd = drop_buy_now_twins(raw[aid])
        twins, dupes = twins + t, dupes + dd
        for dt_, price, source, _, status, url in raw[aid]:
            if status == "ok":
                by_asset[aid].append((dt_, price, source, url))
                n += 1
    print(f"  PSA {grade}: {mirrors} PWCC mirror copies dropped, Fanatics Buy Now copies: {twins} unpaid twin(s) "
          f"and {dupes} duplicate(s) dropped", file=sys.stderr)
    outliers, held_high, single_high = {}, {}, {}
    for aid, v in by_asset.items():
        v.sort()
        hh, hs = [], []
        clean, dropped = drop_outliers(v, held_high=hh, held_single=hs)
        by_asset[aid] = clean
        outliers[aid] = dropped
        if hh:
            held_high[aid] = hh
        if hs:
            single_high[aid] = {(sd, p) for sd, p, _ in hs}
    return by_asset, n, outliers, raw, held_high, single_high


def drop_outliers(sales, held_high=None, held_single=None):
    """Sequential outlier filter. Walk the sales in date order keeping a
    reference price = median of the last OUTLIER_REF accepted sales from the
    past OUTLIER_REF_MAX_AGE; once at least OUTLIER_MIN_ACCEPTED sales are
    accepted, a sale outside [OUTLIER_LOW, OUTLIER_HIGH] x the reference is
    held back. Junk never enters the reference, so a cluster of bogus rows
    can't drag it down — which is what broke a plain neighbour-median filter
    on the 1st Edition Base Set Charizard, where alt.xyz lists more $3k–$26k
    mislabeled "PSA 10" eBay sales in 2026 than real $300k–$950k ones.

    The band and the confirmation rule are asymmetric on purpose (revised
    2026-09-16 after Sid found the first version discarding real moves —
    2,658 cards had their newest sale rejected and were shown a price a
    median 157 days stale). Measured on the full history, a rejected sale on
    the HIGH side was later confirmed by another sale within 35% of it 61%
    of the time at 4–6x and 54% at 6–10x: those are mostly real re-pricings
    (hype cycles, a rising 2025–26 market), not junk. Rejected LOW sales
    were confirmed only a third of the time: that side is where the
    mislabeled lots live. So:
      - high side: band 6x, and TWO consecutive high sales confirm the move
        (both are then accepted and the reference jumps to them);
      - low side: band 1/4x, and FIVE consecutive low sales are needed to
        reset (the Charizard's junk came in runs of up to four);
      - the reference only looks back one year, so a thin card whose last
        dozen accepted sales are years old can't anchor a stale price.
    Result on 2026-09-16 data: newest-sale rejections 2,658 -> 144, sales
    dropped 0.67% -> 0.16%, every known junk case still clean, and the
    sales it still rejects are mostly never confirmed.

    Stale-reference fallback (2026-09-21, after Sid found a PSA 5 sold at
    $31.20 sitting in a Meganium Prime's PSA 10 history): the one-year
    reference left every card with fewer than four sales that year with NO
    filter at all, and 3% of all sales (83k) fall in that gap, including 963
    cards whose newest sale is 10x+ their whole history (alt.xyz's Goldin and
    PWCC ingestion attaches unrelated lots: a "Crown Zenith" $122,000 sale
    whose URL is a signed Steve Jobs job application). So when the year has
    fewer than OUTLIER_MIN_ACCEPTED accepted sales but the card has at least
    OUTLIER_STALE_MIN, the reference is the last OUTLIER_REF accepted sales
    of any age with a wider band, 1/10x .. 10x, and the same confirmation
    runs. Measured on that population: low-side sales below 1/10x are later
    confirmed 5% of the time (junk), high-side sales above 10x about 65-70%
    of the time (mostly real re-pricings of long-dormant vintage cards), so
    the high side is a hold-until-confirmed, not a verdict: the literal sale
    still ships as last_sale_price with last_sale_unconfirmed = 1, and the
    clean price / change columns wait for the second sale.

    Once a run is confirmed the reference really does jump to it: only sales
    from the confirmed run onward feed the reference (a regime), and one such
    sale is enough. Without that, the median of the last 12 accepted sales
    stayed anchored to the old level after a confirmed 10x move and held
    back every later sale at the new level in pairs (seen 2026-09-21 on the
    first version of the stale fallback: 700+ cards flagged unconfirmed on a
    newest sale within 1% of the previous one). And a sale within
    OUTLIER_CONTINUATION of the last accepted sale is accepted whatever the
    median says: a slow-moving 12-sale median can sit just under the band's
    edge after one accepted 9x sale, and the next sale at the same level
    must not be called an outlier.

    A run is confirmed by DISTINCT listings, not by sales (2026-09-28). An
    optional fourth element per sale is its listing URL; repeat sales on one
    URL count once towards OUTLIER_RESET_RUN_LOW/HIGH (a blank or missing
    URL counts as its own listing). Since the store keeps every sale of a
    multi-quantity eBay listing (ingest merge_sales, 2026-09-26), one $15
    Buy It Now that sold ten times — something that is not the card — made
    five "consecutive low sales" on its own and reset EX Dragon Frontiers
    Gold Star Charizard's reference from $58k to $15, so its 90-day change
    read +2,619,900%. Measured over the whole store: 28 of 114 confirmed low
    runs and 11 of 951 confirmed high runs rested on fewer distinct listings
    than the run length.

    Thin cards (2026-09-28): a card with only one or two accepted sales used
    to have no filter at all, so any single lot became its clean price
    unchecked (a BW87 Leafeon promo at $490 -> one $78,000 PWCC lot; an XY
    Mudkip at $3.72M). Correction 2026-10-01: the Leafeon lot (72 bids) is
    real by its lot page, not misattributed as first said; the point is that
    one sale can be either. 437 accepted 10x+ moves sat in that gap, 213 of them a card's
    newest clean sale. Now the first one or two sales are the reference with
    the stale band (1/10x .. 10x), and OUTLIER_THIN_RUN distinct listings
    confirm a move on EITHER side: with a one-sale reference the low side
    can't ask for five, or a card whose first sale was junk would sit on it.
    Where later sales exist, 131 of 224 such jumps held and 59 went back:
    the same hold-until-confirmed trade as the stale fallback.
    Returns (date, price, source) tuples.

    held_high: pass a list to also get the sales still held back on the HIGH
    side at the end (above the band, never confirmed), as (date, price,
    source) tuples in date order. The change columns count those (see
    build: a held-back high sale was later shown real 81% of the time over
    the past year, a held-back low one 17%).

    held_single: pass a list to also get the subset of those held-back high
    sales on a rarely traded card (fewer than OUTLIER_MIN_ACCEPTED accepted
    sales in the year before the sale), as (date, price, source)
    tuples in date order: one real-looking sale on a rarely traded card, held
    only for want of a second (last_sale_single, 2026-10-18; measured 90% real
    against 31% for a held high in the normal band)."""
    keep, dropped = [], 0
    accepted = []  # accepted sales (date, price, source), in date order
    run = []       # consecutive rejected sales, same side: (side, sale, listing, index)
    regime = 0     # index into accepted: the first sale of the last confirmed run (0 = no confirmed move yet)
    held = {}      # index -> (side, sale) for every rejected sale not (yet) confirmed
    for i, sale in enumerate(sales):
        listing = sale[3] if len(sale) > 3 and sale[3] else i
        sale = sale[:3]
        price = sale[1]
        pool = accepted[regime:]
        recent = [a[1] for a in pool[-OUTLIER_REF:] if sale[0] - a[0] <= OUTLIER_REF_MAX_AGE]
        if len(recent) >= (OUTLIER_MIN_ACCEPTED if regime == 0 else 1):
            ref, lo_b, hi_b, band = statistics.median(recent), OUTLIER_LOW, OUTLIER_HIGH, "normal"
        elif len(pool) >= (OUTLIER_STALE_MIN if regime == 0 else 1):
            # stale reference: not enough sales this year, so the last 12 of any age with the wider band
            ref, lo_b, hi_b, band = statistics.median([a[1] for a in pool[-OUTLIER_REF:]]), OUTLIER_STALE_LOW, OUTLIER_STALE_HIGH, "stale"
        elif pool:
            # thin card: one or two accepted sales ever, so the same wide band around them
            ref, lo_b, hi_b, band = statistics.median([a[1] for a in pool]), OUTLIER_STALE_LOW, OUTLIER_STALE_HIGH, "thin"
        else:
            ref, band = None, None
        thin = regime == 0 and 0 < len(pool) < OUTLIER_STALE_MIN
        if ref is not None and not (accepted and 1 / OUTLIER_CONTINUATION <= price / accepted[-1][1] <= OUTLIER_CONTINUATION):
            low, high = price < lo_b * ref, price > hi_b * ref
            if low or high:
                side = "low" if low else "high"
                if run and run[0][0] != side:
                    run = []
                run.append((side, sale, listing, i))
                need = OUTLIER_THIN_RUN if thin else OUTLIER_RESET_RUN_LOW if side == "low" else OUTLIER_RESET_RUN_HIGH
                if len({r[2] for r in run}) >= need:
                    # confirmed move (high) or regime change (low): the run is real, and the reference jumps to it
                    regime = len(accepted)
                    for _, r, _, j in run:
                        keep.append(r)
                        accepted.append(r)
                        held.pop(j, None)
                    dropped -= len(run) - 1
                    run = []
                else:
                    dropped += 1
                    # single: fewer than OUTLIER_MIN_ACCEPTED accepted sales in the year before this one,
                    # counted over every accepted sale (2026-10-21; until then the filter's band, which
                    # after a confirmed move is "normal" from one in-year sale on, so 10 held highs on
                    # cards with 1-3 sales that year were single = 0: Black Star Promo Groudon ex
                    # $96,000 after $9,100 / $12,000 / $45,000). README: "fewer than 4 clean sales".
                    liquid = sum(1 for a in accepted[-OUTLIER_REF:] if sale[0] - a[0] <= OUTLIER_REF_MAX_AGE) >= OUTLIER_MIN_ACCEPTED
                    held[i] = (side, sale, not liquid)
                continue
        run = []
        keep.append(sale)
        accepted.append(sale)
    keep.sort()
    if held_high is not None:
        held_high.extend(sorted(s for side, s, _ in held.values() if side == "high"))
    if held_single is not None:
        held_single.extend(sorted(s for side, s, single in held.values() if side == "high" and single))
    return keep, dropped


def ref_price(sales, at):
    """Median of the up-to-3 most recent sales on or before `at`, within LOOKBACK_DAYS."""
    floor = at - timedelta(days=LOOKBACK_DAYS)
    recent = [p for (sd, p, _) in sales if floor < sd <= at]
    if not recent:
        return None
    return statistics.median(recent[-3:])


def cap_price(sales, at):
    """The price a card counts at in a market cap on `at`: ref_price, else the
    newest clean sale on or before `at` of any age (a card that hasn't sold for
    six months is still worth its last sale). None before its first clean sale."""
    ref = ref_price(sales, at)
    if ref is not None:
        return ref
    before = [p for (sd, p, _) in sales if sd <= at]
    return before[-1] if before else None


def cap_price_date(sales, at):
    """The date of the clean sale cap_price rests on at `at`: the newest clean sale on
    or before `at`, which is the newest of ref_price's up-to-3 when there is one and
    the any-age fallback itself otherwise. None before its first clean sale."""
    before = [sd for (sd, _, _) in sales if sd <= at]
    return before[-1] if before else None


def count_in(sales, start, end):
    return sum(1 for (sd, _, _) in sales if start < sd <= end)


def change_since(clean, counted, start, today):
    """(% change since `start`, whether it rests on a held-back high sale) for
    one change column. `counted` = the card's clean sales plus the ones the
    outlier filter still holds back on the high side (the same list object as
    `clean` when there are none). Blank unless a counted sale landed in the
    window. The flag is set when the figure differs from the clean-only one."""
    chg = pct(ref_price(counted, today), ref_price(counted, start)) if count_in(counted, start, today) > 0 else None
    if counted is clean:
        return chg, False
    base = pct(ref_price(clean, today), ref_price(clean, start)) if count_in(clean, start, today) > 0 else None
    return chg, fmt(chg) != fmt(base)


def single_flag(newest, last, singles):
    """last_sale_single for one card and grade (2026-10-18): newest = the literal newest
    settled sale, last = the newest clean sale, singles = the (date, price) of the held-back
    highs the filter judged in its stale or thin band (clean_grade's single_high). Blank
    when the newest sale is not held (the same test as last_sale_unconfirmed) or there is
    none; 1 when it is one of the singles; else 0."""
    if not (newest and last and (newest[0], newest[1]) != (last[0], last[1]) and newest[0] >= last[0]):
        return ""
    return 1 if (newest[0], newest[1]) in singles else 0


def newest_listed(raw):
    """The newest sale alt.xyz lists for one card and grade, from its raw sales (date, price,
    source, sale_type, status, url), every status but REMOVED (NOT_LISTED: ingest's mark for a
    sale alt.xyz dropped outright, so it cannot be the newest listed one). Returns
    (last_sale_status, newer): the status per SALE_STATUS, a not-completed sale dated on the
    newest day winning the tie in NOT_COMPLETED order; newer = that not-completed sale (the
    highest-priced one when several share the day and state) when the status is not
    completed, else None (2026-10-18; newer added 2026-10-20 for last_sale_newer_*). Status
    blank when there are no listed sales, or the newest day's statuses are all ones
    SALE_STATUS does not know.

    A not-completed sale the outlier filter would hold back on the LOW side, had it completed,
    is another item, not the card's newest sale (2026-10-22, Sid: Base Set Charizard showed an
    unpaid $169 newer sale against its $40,401 last sale; two unpaid $169 Buy It Nows of one
    eBay listing on the PSA 10 record). It is left out here, so the status and newer pair fall
    back to the sale before it. Only sales dated on or after the newest completed one can be
    the newest, so only those are judged. The high side stays: an unpaid or relisted ask far
    above the card is the shill-bid case the status exists to show."""
    listed = [t for t in raw if t[4] not in NOT_LISTED]
    newest_ok = max((t[0] for t in listed if t[4] == "ok"), default=None)
    listed = [t for t in listed if not (t[4] in NOT_COMPLETED and newest_ok is not None and t[0] >= newest_ok and low_outlier(raw, t))]
    if not listed:
        return "", None
    newest_day = max(t[0] for t in listed)
    top = [t for t in listed if t[0] == newest_day]
    states = {t[4] for t in top}
    for st in NOT_COMPLETED:
        if st in states:
            return SALE_STATUS[st], max((t for t in top if t[4] == st), key=lambda t: t[1])
    return (SALE_STATUS["ok"] if "ok" in states else ""), None


def low_outlier(raw, sale):
    """Whether drop_outliers, run over the card's completed sales with `sale` added as if it
    had completed, holds `sale` back on the LOW side (newest_listed's wrong-item test,
    2026-10-22). raw = the card's raw sales (date, price, source, sale_type, status, url)."""
    seq = sorted([(t[0], t[1], t[2], t[5] or "") for t in raw if t[4] == "ok"] + [(sale[0], sale[1], sale[2], sale[5] or "")])
    held = []
    keep, _ = drop_outliers(seq, held_high=held)
    key = (sale[0], sale[1])
    return sum(1 for t in keep + held if (t[0], t[1]) == key) < sum(1 for t in seq if (t[0], t[1]) == key)


def sale_status(raw):
    """last_sale_status for one card and grade (2026-10-18): see newest_listed."""
    return newest_listed(raw)[0]


def newer_cols(raw, prefix=""):
    """last_sale_status plus last_sale_newer_price / last_sale_newer_date (2026-10-20, Sid's
    ask: the pending sale's price and date in the row, not only in the dropdown): the newer,
    not-completed sale behind a status of pending / unpaid / relisted; both blank when the
    status is completed or blank."""
    status, newer = newest_listed(raw)
    return {prefix + "last_sale_status": status,
            prefix + "last_sale_newer_price": fmt(newer[1]) if newer else "",
            prefix + "last_sale_newer_date": newer[0].isoformat() if newer else ""}


def load_title_checks(store):
    """history/sale_title_checks.csv (sale_title_check.py): (item_id, asset_id, grade) -> status."""
    path = store / TITLE_CHECKS
    return {(r["item_id"], r["asset_id"], r["grade"]): r["status"] for r in read_csv(path)} if path.exists() else {}


def title_check(newest, aid, grade, checks):
    """last_sale_title_check (2026-10-20): what eBay's title of the sold item said about the
    sale in last_sale_* (newest = that raw sale; its URL carries the eBay item id). Blank when
    the sale is not an eBay item or has not been asked about."""
    if not newest or not checks:
        return ""
    iid = ebay_item_id(newest[5])
    return checks.get((iid, aid, grade), "") if iid else ""


def status_counts(rows, col, values=("completed", "pending", "unpaid", "relisted")):
    """summary.json: how many rows carry each value of a status column (blank rows not counted)."""
    return {s: sum(1 for r in rows if r[col] == s) for s in values}


def pct(now, before):
    if now is None or before is None or before <= 0:
        return None
    return round((now / before - 1) * 100, 2)


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v))
    return str(v)


def to_int(s):
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def psa9_cols(aid, num, scraped_day, s9, raw9, ref10, today, held9=None, singles9=None, checks=None):
    """The PSA 9 columns for one card (PSA9_COLS and PSA9_WINDOW_COLS). pop_at_grade_9
    comes with every run (it is in the same pop response as PSA 10); the sale columns
    only exist for cards some run scraped with --also-grade 9 (psa9_scraped_date), so
    blank there means "not collected", while psa9_sales_total = 0 means none sold.
    held9 = the PSA 9 sales the outlier filter still holds back on the high side: the
    change columns count them, exactly as the PSA 10 ones do (change_since). singles9 =
    the (date, price) of those held in the stale/thin band, for psa9_last_sale_single;
    psa9_last_sale_status and the psa9_last_sale_newer_* pair come from raw9 (2026-10-18 /
    10-20); checks = load_title_checks for psa9_last_sale_title_check (2026-10-20)."""
    out = {c: "" for c in PSA9_COLS + PSA9_WINDOW_COLS + ["psa9_last_sale_single", "psa9_last_sale_status",
                                                          "psa9_last_sale_newer_price", "psa9_last_sale_newer_date", "psa9_last_sale_title_check"]}
    out["pop_at_grade_9"] = num.get("pop_at_grade_9", "")
    if not scraped_day and not raw9:
        return out
    out["psa9_scraped_date"] = scraped_day or ""
    last = s9[-1] if s9 else None
    ok = [t for t in raw9 if t[4] == "ok"]
    newest = max(ok) if ok else None
    if newest:
        out["psa9_last_sale_price"], out["psa9_last_sale_date"], out["psa9_last_sale_source"] = fmt(newest[1]), newest[0].isoformat(), newest[2]
    out["psa9_clean_last_sale_price"] = fmt(last[1]) if last else ""
    out["psa9_last_sale_unconfirmed"] = 1 if (newest and last and (newest[0], newest[1]) != (last[0], last[1]) and newest[0] >= last[0]) else 0
    out["psa9_last_sale_single"] = single_flag(newest, last, singles9 or ())          # 2026-10-18
    out.update(newer_cols(raw9, prefix="psa9_"))                                      # status + newer pair (2026-10-20)
    out["psa9_last_sale_title_check"] = title_check(newest, aid, "9.0", checks or {})
    ref9 = ref_price(s9, today)
    out["psa9_median_last_3"] = fmt(ref9)
    # The window columns, by the PSA 10 functions over the PSA 9 sales (2026-10-17; before that
    # only the 30-day pair existed, and it counted clean sales only). As for PSA 10, the change
    # columns count the held-back HIGH sales and psa9_chg_held_windows names the windows that do;
    # volume and every price level (psa9_median_last_3, psa9_cap_price*) are clean sales only.
    counted = sorted(s9 + held9) if held9 else s9
    held_windows = set()
    for label, n in CAP_WINDOWS.items():
        start = today - timedelta(days=n)
        out[f"psa9_volume_{label}"] = count_in(s9, start, today)
        chg, held = change_since(s9, counted, start, today)
        out[f"psa9_price_chg_{label}_pct"] = fmt(chg)
        if held:
            held_windows.add(label)
    out["psa9_chg_held_windows"] = " ".join(w for w in CAP_WINDOWS if w in held_windows)
    out["psa9_cap_price"] = fmt(cap_price(s9, today))
    for label, n in CAP_WINDOWS.items():
        out[f"psa9_cap_price_{label}_ago"] = fmt(cap_price(s9, today - timedelta(days=n)))
    out["psa9_sales_total"] = len(s9)
    out["psa9_to_psa10_ratio"] = f"{ref9 / ref10:.4f}" if (ref9 and ref10) else ""
    return out


def norm_grade(s):
    """'10' -> '10.0', so a listing row's grade matches LIVE_CHECK_COLS; anything else as is."""
    try:
        return f"{float(s):.1f}"
    except (TypeError, ValueError):
        return s or ""


def load_live(store):
    """{(asset_id, grade): [listing rows]} from history/live_listings.csv (absent before
    2026-09-24; PSA 10 rows only until the scraper runs with --also-listings)."""
    path = store / "live_listings.csv"
    out = defaultdict(list)
    if path.exists():
        for r in read_csv(path):
            out[(r["asset_id"], norm_grade(r["grade"]))].append(r)
    return out


def to_float(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def running_auctions(listings):
    """The auction rows with an end time, soonest first (as instants: a stored end may still
    carry CardHobby's -04:00 offset, see ingest.utc_iso)."""
    return sorted((r for r in listings if r["listing_type"] == "AUCTION" and when(r["end_date"])), key=lambda r: when(r["end_date"]))


def lowest_bin(listings):
    """The cheapest priced Buy It Now row, or None."""
    bins = [r for r in listings if r["listing_type"] != "AUCTION" and to_float(r["buy_it_now_price"])]
    return min(bins, key=lambda r: to_float(r["buy_it_now_price"])) if bins else None


def live_check_time(checked_at, listings):
    """The check time the live columns are built on: the card's own per-card check, or, when
    it has none but a bulk pull saw a listing for it (alt.xyz's own listings, source "Alt",
    2026-10-06; Fanatics Collect's marketplace, via "fanatics", 2026-10-15), the time of that
    pull. So a card never checked at a grade still shows those listings (Sid: 252 PSA 9
    cards), while a card with neither stays blank = unknown: the fallback only applies when
    there is a listing, so it never manufactures a "checked, nothing listed" zero. In that
    case the counts cover the bulk sources only (the other sites were not asked)."""
    if checked_at:
        return checked_at
    return max((r["checked_at"] for r in listings if (r["source"] == "Alt" or r.get("via") == "fanatics") and r["checked_at"]),
               default="")


def live_cols(checked_at, listings, prefix=""):
    """The live-listing columns for one card (see the module doc). prefix="psa9_" names the
    PSA 9 set (PSA9_LIVE_COLS): same rules, fed the card's PSA 9 rows and PSA 9 check time."""
    out = {c: "" for c in LIVE_COLS}
    if not checked_at:
        return {prefix + c: v for c, v in out.items()}
    out["listings_checked_at"] = checked_at
    auctions = running_auctions(listings)
    out["live_auction_count"] = len(auctions)
    if auctions:
        nxt = auctions[0]
        out["next_auction_end"] = utc_iso(nxt["end_date"])     # UTC, whatever offset the store row carries
        out["next_auction_bid"] = fmt(to_float(nxt["current_bid"]))
        out["next_auction_bid_count"] = nxt["bid_count"]
        out["next_auction_source"] = nxt["source"]
        out["next_auction_url"] = nxt["url"]
        out["last_auction_end"] = utc_iso(auctions[-1]["end_date"])
    low = lowest_bin(listings)
    if low:
        out["lowest_bin_price"] = fmt(to_float(low["buy_it_now_price"]))
        out["lowest_bin_source"] = low["source"]
        out["lowest_bin_url"] = low["url"]
    return {prefix + c: v for c, v in out.items()}


def listing_age_cols(checked_at, listings, ref, prefix=""):
    """lowest_bin_first_seen and next_auction_bid_suspect for one card and grade (see the
    module doc): the first-seen day of the row live_cols picks as the lowest BIN, and the
    next auction's bid against `ref` (the grade's clean reference price, None = unknown)."""
    out = {"lowest_bin_first_seen": "", "next_auction_bid_suspect": ""}
    if checked_at:
        low = lowest_bin(listings)
        if low:
            out["lowest_bin_first_seen"] = low.get("first_seen", "")
        auctions = running_auctions(listings)
        bid = to_float(auctions[0]["current_bid"]) if auctions else None
        if bid is not None and ref:
            out["next_auction_bid_suspect"] = 1 if bid > SUSPECT_BID_MULT * ref else 0
    return {prefix + c: v for c, v in out.items()}


def auction_rows(aid, grade, checked_at, listings, ref):
    """latest/live_auctions.csv rows for one card and grade (see the module doc): every auction
    live_cols counts, soonest first, each bid judged like next_auction_bid_suspect against `ref`."""
    if not checked_at:
        return []
    out = []
    for r in running_auctions(listings):
        bid = to_float(r["current_bid"])
        out.append({"asset_id": aid, "grade": grade, "source": r["source"], "end": utc_iso(r["end_date"]),
                    "bid": fmt(bid), "bid_count": r["bid_count"], "url": r["url"],
                    "bid_suspect": "" if bid is None or not ref else (1 if bid > SUSPECT_BID_MULT * ref else 0),
                    "first_seen": r.get("first_seen", ""), "checked_at": r["checked_at"]})
    return out


def bin_suspect(row, ref, prefix=""):
    """lowest_bin_suspect for one card and grade (see the module doc): the lowest BIN's ask
    against `ref` (cap_price at that grade, None = no clean sale ever)."""
    price = to_float(row[prefix + "lowest_bin_price"])
    v = "" if price is None or not ref else (1 if price > SUSPECT_BID_MULT * ref or price < SUSPECT_ASK_LOW * ref else 0)
    return {prefix + "lowest_bin_suspect": v}


def bin_ref_date(row, sales, today, prefix=""):
    """lowest_bin_ref_date for one card and grade (see the module doc): the date of the
    clean sale the row's lowest_bin_suspect was judged against (cap_price_date), filled
    exactly when that flag is 0 or 1 and blank when the flag is blank. Needs
    bin_suspect applied to `row` first."""
    judged = row[prefix + "lowest_bin_suspect"] != ""
    ref_date = cap_price_date(sales, today) if judged else None
    return {prefix + "lowest_bin_ref_date": ref_date.isoformat() if ref_date else ""}


def load_ebay_live(store):
    """{eBay item id: when eBay last called it live} from history/ebay_checks.csv
    (ebay_verify.py; absent before 2026-10-06). Dead listings are already out of
    live_listings.csv, so only the live verdicts matter here."""
    path = store / "ebay_checks.csv"
    if not path.exists():
        return {}
    return {r["item_id"]: r["checked_at"] for r in read_csv(path) if r["status"] == "live"}


def ebay_verified_at(row, ebay_live, prefix=""):
    """lowest_bin_verified_at for one card and grade: when eBay last confirmed the listing in
    lowest_bin_url is live; blank = not an eBay listing, or not asked yet."""
    from ebay_verify import item_id   # noqa: E402
    iid = item_id(row.get(prefix + "lowest_bin_url"))
    return {prefix + "lowest_bin_verified_at": ebay_live.get(iid, "") if iid else ""}


def held_side(status, sd, price, clean_keys, high_keys):
    """(outlier, outlier_side) of one sale in recent_sales/ (and the every-grade sale files): outlier 1 = a
    completed sale the outlier filter holds back, 0 otherwise; outlier_side = "high" when it is held above
    the band (drop_outliers' held_high), "low" when below, blank when not held (2026-12-05, Sid: say which
    side, as the sale-history release does). clean_keys / high_keys = {(date, price)} of the card's
    accepted and held-high sales at that grade."""
    if status != "ok" or (sd, price) in clean_keys:
        return 0, ""
    return 1, ("high" if (sd, price) in high_keys else "low")


def write_recent(recent_dir, raw_sales, sales, held_high=None):
    recent_dir.mkdir(parents=True, exist_ok=True)
    for old_f in recent_dir.glob("*.csv"):
        old_f.unlink()
    rshards = defaultdict(list)
    n_recent = 0
    held_high = held_high or {}
    for aid, lst in raw_sales.items():
        clean_keys = {(t[0], t[1]) for t in sales.get(aid, [])}
        high_keys = {(t[0], t[1]) for t in held_high.get(aid, [])}
        lst.sort(reverse=True)
        for sd, price, src, stype, status, url in lst[:RECENT_N]:
            outlier, side = held_side(status, sd, price, clean_keys, high_keys)
            rshards[aid[:2]].append([aid, sd.isoformat(), fmt(price), src, stype, status, outlier, side, sale_link(url)])
            n_recent += 1
    for shard, rows_ in rshards.items():
        with open(recent_dir / f"{shard}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(RECENT_COLS)
            w.writerows(rows_)
    return n_recent


def write_clean_sales(clean_dir, by_grade):
    """latest/clean_sales/<YYYY-MM>.csv + manifest.json (see the module doc).
    by_grade = {"10": clean sales by asset, "9": ...}, each list of (date, price, source)
    ascending. Returns (months, sales)."""
    clean_dir.mkdir(parents=True, exist_ok=True)
    months = defaultdict(lambda: defaultdict(list))     # "YYYY-MM" -> (asset_id, grade) -> ["DD:price"]
    for grade, sales in by_grade.items():
        for aid, lst in sales.items():
            for sd, price, _ in lst:
                months[sd.isoformat()[:7]][(aid, grade)].append(f"{sd.day}:{fmt(price)}")
    manifest, n_sales = {}, 0
    for month in sorted(months):
        lines = [",".join(CLEAN_SALES_COLS)]
        n = 0
        for (aid, grade), v in sorted(months[month].items()):
            lines.append(f"{aid},{grade},{' '.join(v)}")
            n += len(v)
        data = ("\n".join(lines) + "\n").encode("utf-8")
        (clean_dir / f"{month}.csv").write_bytes(data)
        manifest[month] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "sales": n}
        n_sales += n
    for old in clean_dir.glob("*.csv"):
        if old.stem not in manifest:
            old.unlink()
    with open(clean_dir / "manifest.json", "w") as f:
        json.dump({"columns": CLEAN_SALES_COLS, "sales": "space-separated day-of-month:price, ascending",
                   "months": manifest}, f, indent=1)
        f.write("\n")
    return len(manifest), n_sales


def build(store=HERE, out=LATEST):
    assets = {a["asset_id"]: a for a in read_csv(store / "assets.csv")}
    daily, days = load_daily(store)
    today = d(days[-1])
    by_grade = load_sales(store)
    sales, n_sales, outliers, raw_sales, held_high, single_high = by_grade["10.0"]
    sales9, n_sales9, _, raw_sales9, held_high9, single_high9 = by_grade["9.0"]
    print(f"{len(assets)} assets, {len(days)} daily files ({days[0]}..{days[-1]}), {n_sales} PSA 10 sales, {n_sales9} PSA 9 sales")

    live = load_live(store)
    ebay_live = load_ebay_live(store)
    title_checks = load_title_checks(store)          # 2026-10-20
    # Newest numbers per asset, the first day each asset appears, and per grade the newest
    # successful live-listings check (a run whose check failed, or that never asked at that
    # grade, leaves the column blank).
    latest_row, first_day, checked_at = {}, {}, {g: {} for g in LIVE_CHECK_COLS}
    for day in days:
        for aid, row in daily[day].items():
            latest_row[aid] = (day, row)
            first_day.setdefault(aid, day)
            for g, col in LIVE_CHECK_COLS.items():
                if row.get(col):
                    checked_at[g][aid] = max(checked_at[g].get(aid, ""), row[col])
    # A record alt.xyz no longer indexes leaves the feed (2026-10-21, Sid: a stale "English Holo" twin of
    # the Delta Species Groudon Star, last seen 09-11, made his matcher skip the card). Every live asset
    # is refreshed within 7 days (the nightly scope nightly, the rest on Sunday's full run), so one that
    # has not been seen for more than DROPPED_AFTER_DAYS (two missed Sundays) is gone from alt.xyz's
    # index: renamed, merged into another record or removed. The row comes back by itself if the record
    # reappears; its sales stay in the store. 18 of 68,189 on the 10-20 feed.
    dropped_unlisted = sorted(aid for aid, (day, _) in latest_row.items() if (today - d(day)).days > DROPPED_AFTER_DAYS)
    for aid in dropped_unlisted:
        del latest_row[aid]
    print(f"  {len(dropped_unlisted)} record(s) alt.xyz has not listed for more than {DROPPED_AFTER_DAYS} days left out", file=sys.stderr)
    # Newest run that also pulled PSA 9 sales, per asset (--also-grade 9).
    psa9_day = {}
    for day in days:
        for aid, row in daily[day].items():
            if "9.0" in (row.get("extra_grades") or "").split():
                psa9_day[aid] = day
    # Newest daily file at least 30 days old, per asset.
    cutoff30 = (today - timedelta(days=30)).isoformat()
    pop_30 = {}
    for day in days:
        if day > cutoff30:
            break
        for aid, row in daily[day].items():
            p = to_int(row.get("pop_at_grade"))
            if p is not None:
                pop_30[aid] = p

    rows, auctions = [], []   # auctions: latest/live_auctions.csv (2026-11-02)
    filled = defaultdict(int)
    for aid in sorted(latest_row):
        day, num = latest_row[aid]
        ident = assets.get(aid, {})
        row = {"input": f"asset:{aid}", "asset_id": aid}
        for c in CARD_COLS:
            if c in row:
                continue
            row[c] = ident.get(c, "") if c in ident else num.get(c, "")

        s = sales.get(aid, [])
        last = s[-1] if s else None
        row["clean_last_sale_price"] = fmt(last[1]) if last else ""
        row["clean_last_sale_date"] = last[0].isoformat() if last else ""
        row["clean_last_sale_source"] = last[2] if last else ""
        row["outliers_excluded"] = outliers.get(aid, 0)
        # the literal newest unflagged sale, from the raw list (newest of status ok)
        raw_ok = [t for t in raw_sales.get(aid, []) if t[4] == "ok"]
        newest = max(raw_ok) if raw_ok else None
        if newest and (row["last_sale_date"], to_float(row["last_sale_price"])) != (newest[0].isoformat(), newest[1]):
            # last_sale_* = this sale, the one every flag below is about (2026-10-21; as psa9_cols has
            # always done). Until then the three columns were alt.xyz's own last-sale field from the
            # scrape, which lags the card's sale list on a few cards a day (7 on 2026-10-20: Base Set 2
            # Bill #118 showed its clean 07-23 $86.55 sale as last_sale_* with last_sale_single = 1,
            # while the single sale behind the flag was a held 09-03 $976 Goldin lot) and once carried a
            # sale of another grade (a PSA 9 $275,000 lot as a Venusaur promo's PSA 10 last sale).
            # Written the scraper's way (a float, "302.0") so the column's format does not change.
            row["last_sale_price"], row["last_sale_date"], row["last_sale_source"] = str(float(newest[1])), newest[0].isoformat(), newest[2]
        row["last_sale_unconfirmed"] = 1 if (newest and last and (newest[0], newest[1]) != (last[0], last[1]) and newest[0] >= last[0]) else 0
        row["last_sale_single"] = single_flag(newest, last, single_high.get(aid, ()))        # 2026-10-18
        row.update(newer_cols(raw_sales.get(aid, [])))                                      # status + newer pair (2026-10-20)
        row["last_sale_title_check"] = title_check(newest, aid, "10.0", title_checks)
        ref_now = ref_price(s, today)
        row["median_last_3"] = fmt(ref_now)
        # The change columns also count the sales the filter holds back on the
        # HIGH side (2026-10-01, Samay: held-back sales were leaving the cards
        # that moved out of the category %). Volume and every price level
        # (median_last_3, cap_price, clean_*) stay on clean sales only.
        hh = held_high.get(aid)
        counted = sorted(s + hh) if hh else s
        held_windows = set()
        for label, n in WINDOWS.items():
            start = today - timedelta(days=n)
            row[f"volume_{label}"] = count_in(s, start, today)
            chg, held = change_since(s, counted, start, today)
            row[f"price_chg_{label}_pct"] = fmt(chg)
            if chg is not None:
                filled[f"price_chg_{label}_pct"] += 1
            if held:
                held_windows.add(label)
        for label, n in EXTRA_WINDOWS.items():
            start = today - timedelta(days=n)
            row[f"volume_{label}"] = count_in(s, start, today)
            chg, held = change_since(s, counted, start, today)
            row[f"price_chg_{label}_pct"] = fmt(chg)
            if held:
                held_windows.add(label)
        row["chg_held_windows"] = " ".join(w for w in CAP_WINDOWS if w in held_windows)
        if held_windows:
            filled["chg_held_windows"] += 1
        row["cap_price"] = fmt(cap_price(s, today))
        for label, n in CAP_WINDOWS.items():
            row[f"cap_price_{label}_ago"] = fmt(cap_price(s, today - timedelta(days=n)))

        pop_now = to_int(num.get("pop_at_grade"))
        p30 = pop_30.get(aid)
        row["pop_30d_ago"] = fmt(p30)
        row["pop_chg_30d"] = fmt(pop_now - p30) if (pop_now is not None and p30 is not None) else ""
        mc = None
        ref_c = ref_price(counted, today)   # = ref_now unless the card has held-back high sales
        if pop_now and p30 and ref_c is not None and count_in(counted, today - timedelta(days=30), today) > 0:
            ref_30 = ref_price(counted, today - timedelta(days=30))
            mc = pct(ref_c * pop_now, ref_30 * p30) if ref_30 else None
        row["mkt_cap_chg_30d_pct"] = fmt(mc)
        if mc is not None:
            filled["mkt_cap_chg_30d_pct"] += 1
        row["sales_first_date"] = s[0][0].isoformat() if s else ""
        row["sales_total"] = len(s)
        row["history_days"] = (today - d(first_day[aid])).days
        row.update(psa9_cols(aid, num, psa9_day.get(aid), sales9.get(aid, []), raw_sales9.get(aid, []), ref_now, today,
                             held_high9.get(aid), single_high9.get(aid), title_checks))
        if row["psa9_last_sale_price"]:
            filled["psa9_last_sale_price"] += 1
        for c in ("psa9_price_chg_30d_pct", "psa9_price_chg_1y_pct", "psa9_chg_held_windows"):
            if row[c] != "":
                filled[c] += 1
        t10 = live_check_time(checked_at["10.0"].get(aid), live.get((aid, "10.0"), []))
        t9 = live_check_time(checked_at["9.0"].get(aid), live.get((aid, "9.0"), []))
        row.update(live_cols(t10, live.get((aid, "10.0"), [])))
        row.update(live_cols(t9, live.get((aid, "9.0"), []), prefix="psa9_"))
        row.update(listing_age_cols(t10, live.get((aid, "10.0"), []), ref_now))
        row.update(ebay_verified_at(row, ebay_live))
        row.update(ebay_verified_at(row, ebay_live, prefix="psa9_"))
        row.update(listing_age_cols(t9, live.get((aid, "9.0"), []),
                                    to_float(row["psa9_median_last_3"]), prefix="psa9_"))
        auctions += auction_rows(aid, "10", t10, live.get((aid, "10.0"), []), ref_now)
        auctions += auction_rows(aid, "9", t9, live.get((aid, "9.0"), []), to_float(row["psa9_median_last_3"]))
        for c in ("lowest_bin_first_seen", "psa9_lowest_bin_first_seen"):
            if row[c]:
                filled[c] += 1
        row.update(bin_suspect(row, to_float(row["cap_price"])))
        row.update(bin_suspect(row, cap_price(sales9.get(aid, []), today), prefix="psa9_"))
        row.update(bin_ref_date(row, s, today))                                    # 2026-10-10
        row.update(bin_ref_date(row, sales9.get(aid, []), today, prefix="psa9_"))
        for c in ("next_auction_bid_suspect", "psa9_next_auction_bid_suspect") + tuple(BIN_SUSPECT_COLS):
            if row[c] == 1:
                filled[c] += 1
        rows.append(row)

    out.mkdir(parents=True, exist_ok=True)
    with open(out / "cards.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CARD_COLS + DERIVED_COLS + PSA9_COLS + LIVE_COLS + PSA9_LIVE_COLS + CAP_COLS + HELD_COLS + LISTING_AGE_COLS + EBAY_COLS + BIN_SUSPECT_COLS + BIN_REF_DATE_COLS + PSA9_WINDOW_COLS + SINGLE_COLS + NEWER_COLS + TITLE_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    auctions.sort(key=lambda a: (a["asset_id"], a["grade"] != "10", when(a["end"])))
    with open(out / "live_auctions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LIVE_AUCTIONS_COLS)
        w.writeheader()
        w.writerows(auctions)

    # Weekly PSA 10 sale series per asset, for real charts. Sharded into 256
    # files by the first two hex digits of the asset id (latest/series/ab.csv)
    # so a server can read one ~200 KB file per lookup instead of loading
    # ~60 MB of series into memory, and so a day's new sales touch only the
    # shards they belong to in git.
    n_series = 0
    series_dir = out / "series"
    series_dir.mkdir(exist_ok=True)
    for old in series_dir.glob("*.csv"):
        old.unlink()
    shards = defaultdict(list)
    for aid in sorted(sales):
        weeks = defaultdict(list)
        for sd, p, _ in sales[aid]:
            weeks[sd - timedelta(days=sd.weekday())].append(p)
        for wk in sorted(weeks):
            ps = weeks[wk]
            shards[aid[:2]].append([aid, wk.isoformat(), len(ps), fmt(statistics.median(ps)), fmt(min(ps)), fmt(max(ps))])
            n_series += 1
    for shard, rows_ in shards.items():
        with open(series_dir / f"{shard}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(SERIES_COLS)
            w.writerows(rows_)

    # Last RECENT_N sales per asset, newest first, flagged rows included with
    # their status, held-back rows marked outlier=1 and outlier_side high / low — for the app's "last 10
    # sales" dropdown. Sharded like series/. PSA 9 gets the same files under
    # recent_sales_psa9/.
    n_recent = write_recent(out / "recent_sales", raw_sales, sales, held_high)
    n_recent9 = write_recent(out / "recent_sales_psa9", raw_sales9, sales9, held_high9)
    # Every clean sale, by month, with a manifest (see the module doc).
    n_clean_months, n_clean = write_clean_sales(out / "clean_sales", {"10": sales, "9": sales9})

    summary = {
        "data_date": today.isoformat(),
        # UTC with offset (+00:00) since 2026-10-17; naive local time before (PokeSniper compares it as a string)
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "daily_files": len(days),
        "first_daily": days[0],
        "assets": len(rows),
        "psa10_sales": n_sales,
        "outliers_excluded": sum(outliers.values()),
        "series_rows": n_series,
        "recent_sales_rows": n_recent,
        "psa9_sales": n_sales9,
        "psa9_recent_sales_rows": n_recent9,
        "clean_sales_months": n_clean_months,
        "clean_sales": n_clean,
        "rows_with_psa9_last_sale": filled["psa9_last_sale_price"],
        "rows_unconfirmed_last_sale": sum(1 for r in rows if r["last_sale_unconfirmed"] == 1),
        "rows_chg_counts_held_high": filled["chg_held_windows"],
        "rows_psa9_chg_counts_held_high": filled["psa9_chg_held_windows"],          # 2026-10-17
        "rows_single_last_sale": sum(1 for r in rows if r["last_sale_single"] == 1),          # 2026-10-18
        "rows_dropped_unlisted": len(dropped_unlisted),                                      # 2026-10-21: records alt.xyz no longer indexes, left out
        "rows_psa9_single_last_sale": sum(1 for r in rows if r["psa9_last_sale_single"] == 1),
        "last_sale_status_counts": status_counts(rows, "last_sale_status"),
        "psa9_last_sale_status_counts": status_counts(rows, "psa9_last_sale_status"),
        "rows_newer_sale": sum(1 for r in rows if r["last_sale_newer_price"]),          # 2026-10-20
        "rows_psa9_newer_sale": sum(1 for r in rows if r["psa9_last_sale_newer_price"]),
        "last_sale_title_check_counts": status_counts(rows, "last_sale_title_check", TITLE_STATUSES),
        "psa9_last_sale_title_check_counts": status_counts(rows, "psa9_last_sale_title_check", TITLE_STATUSES),
        "rows_listings_checked": sum(1 for r in rows if r["listings_checked_at"]),
        "rows_with_live_auction": sum(1 for r in rows if r["live_auction_count"]),
        "rows_with_bin_listing": sum(1 for r in rows if r["lowest_bin_price"]),
        "rows_bin_ebay_verified": sum(1 for r in rows if r["lowest_bin_verified_at"]),          # 2026-10-06
        "rows_psa9_bin_ebay_verified": sum(1 for r in rows if r["psa9_lowest_bin_verified_at"]),
        "rows_bin_suspect": filled["lowest_bin_suspect"],          # 2026-10-09
        "rows_psa9_bin_suspect": filled["psa9_lowest_bin_suspect"],
        "rows_bin_first_seen_known": filled["lowest_bin_first_seen"],          # 2026-10-03
        "rows_next_auction_bid_suspect": filled["next_auction_bid_suspect"],
        "rows_psa9_bin_first_seen_known": filled["psa9_lowest_bin_first_seen"],
        "rows_psa9_next_auction_bid_suspect": filled["psa9_next_auction_bid_suspect"],
        "rows_psa9_listings_checked": sum(1 for r in rows if r["psa9_listings_checked_at"]),
        "rows_with_psa9_live_auction": sum(1 for r in rows if r["psa9_live_auction_count"]),
        "rows_with_psa9_bin_listing": sum(1 for r in rows if r["psa9_lowest_bin_price"]),
        "live_auctions": {g: sum(1 for a in auctions if a["grade"] == g) for g in ("10", "9")},          # 2026-11-02
        "live_auctions_bid_suspect": sum(1 for a in auctions if a["bid_suspect"] == 1),
        "rows_with": {k: filled[k] for k in ("price_chg_30d_pct", "price_chg_90d_pct", "price_chg_1y_pct", "mkt_cap_chg_30d_pct",
                                             "psa9_price_chg_30d_pct", "psa9_price_chg_1y_pct")},
    }
    # The newest nightly's account of itself (history/last_run.json, from the run's run_stats.json via
    # history/ingest.py, 2026-10-17): scrape counts, listings checks failed, the Alt / Fanatics pulls and
    # the gate verdict, so a reader can tell a full day from a partial one. Absent until the first such run.
    last_run = store / "last_run.json"
    if last_run.exists():
        with open(last_run, encoding="utf-8") as f:
            summary["last_run"] = json.load(f)
    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"wrote {out}/cards.csv ({len(rows)} rows), series/*.csv ({n_series} rows in {len(shards)} shards)")
    print("rows with a value:", summary["rows_with"])
    return summary


if __name__ == "__main__":
    build()
