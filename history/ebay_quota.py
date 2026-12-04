#!/usr/bin/env python3
"""eBay's daily Browse quota: when its day starts, and how much of it is left (2026-12-04).

    python3 history/ebay_quota.py day-start    # the current quota day's start, UTC, e.g. 2026-12-04T08:00:00Z
    python3 history/ebay_quota.py remaining    # "<remaining> <limit> <reset>" for buy.browse; exit 2 if eBay can't say

Why: the quota (5,000 Browse calls a day) resets at midnight Pacific time, which is 07:00 UTC
in summer time and 08:00 UTC in winter. The workflow assumed 07:00 UTC all year. On 2026-12-04
GitHub started the eBay check at 06:58 UTC, in the same Pacific day as the 12-03 09:06 UTC run.
The quota was used up, so it got 0 answers, and its 07:04 UTC commit made the guard skip the
day's later cron slots.

day-start      the guard (nightly/already_ran.sh) counts only an eBay check committed after this.
remaining      run_ebay_verify.sh asks before spending anything. Too little left means the day has
               not reset yet: stop without committing so a later slot does the day. Otherwise cap
               the budget at what is left. eBay's Developer Analytics getRateLimits is a separate
               API from Browse. Its counts lag (seen 2026-12-04): at 08:06 UTC it still said 0 left
               while the reset field already showed the next day, a real lookup got 429, and by
               08:19 lookups worked again. Right after a successful lookup it still said 5,000 left.
               So right after the reset it can still say 0, and a later slot does the day. During
               the day it can say more is left than really is, and the run's own 429 stop covers that.

Standard library only. `remaining` needs EBAY_CLIENT_ID / EBAY_CLIENT_SECRET (env or ~/.ebay_keys).
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ebay_verify import Ebay, load_keys   # noqa: E402

PACIFIC = ZoneInfo("America/Los_Angeles")
RATE_URL = "https://api.ebay.com/developer/analytics/v1_beta/rate_limit/?api_context=buy&api_name=browse"
RESOURCE = "buy.browse"   # get_item_by_legacy_id's bucket (buy.browse.item.bulk = getItems has its own)


def day_start(now=None):
    """Midnight Pacific of the quota day `now` falls in, as a UTC ISO-8601 Z string."""
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(PACIFIC).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_rates(body, resource=RESOURCE):
    """(remaining, limit, reset) of one resource in a getRateLimits body, or None."""
    for api in body.get("rateLimits") or []:
        for res in api.get("resources") or []:
            if res.get("name") == resource:
                for rate in res.get("rates") or []:
                    if "remaining" in rate and "limit" in rate:
                        return int(rate["remaining"]), int(rate["limit"]), rate.get("reset", "")
    return None


def remaining(keys, urlopen=None):
    """(remaining, limit, reset) for buy.browse from eBay, or None when eBay does not say."""
    ebay = Ebay(keys, urlopen)
    req = urllib.request.Request(RATE_URL, headers={"Authorization": f"Bearer {ebay.bearer()}", "Accept": "application/json"})
    try:
        with ebay.urlopen(req, timeout=30) as r:
            return parse_rates(json.loads(r.read()))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "day-start":
        print(day_start())
        return 0
    if cmd == "remaining":
        keys = load_keys()
        if not keys:
            print("ebay quota: no EBAY_CLIENT_ID / EBAY_CLIENT_SECRET", file=sys.stderr)
            return 2
        try:
            got = remaining(keys)
        except RuntimeError as e:   # the token request failed
            print(f"ebay quota: {e}", file=sys.stderr)
            return 2
        if got is None:
            print("ebay quota: getRateLimits gave no buy.browse rate", file=sys.stderr)
            return 2
        print(*got)
        return 0
    print(__doc__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
