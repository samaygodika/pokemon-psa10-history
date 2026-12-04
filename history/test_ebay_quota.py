#!/usr/bin/env python3
"""Checks for history/ebay_quota.py and the quota gate in nightly/run_ebay_verify.sh (2026-12-04).

    python3 history/test_ebay_quota.py

Plain asserts, no pytest. Nothing here talks to eBay: urlopen is faked, and the shell test runs
a copy of run_ebay_verify.sh in a temp folder with a fake $PYTHON that answers the quota call and
records every other call."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "history"))
import ebay_quota as eq   # noqa: E402

KEYS = {"EBAY_CLIENT_ID": "id", "EBAY_CLIENT_SECRET": "secret"}
# the shape eBay returned on 2026-12-04 (trimmed)
RATES = {"rateLimits": [{"apiContext": "buy", "apiName": "Browse", "apiVersion": "v1", "resources": [
    {"name": "buy.browse", "rates": [{"count": 5000, "limit": 5000, "remaining": 0, "reset": "2026-12-04T08:00:00.000Z", "timeWindow": 86400}]},
    {"name": "buy.browse.item.bulk", "rates": [{"count": 0, "limit": 5000, "remaining": 5000, "reset": "2026-12-04T08:00:00.000Z", "timeWindow": 86400}]}]}]}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(rate_body=None, rate_error=None):
    def urlopen(req, timeout=None):
        url = req.full_url
        if "oauth2/token" in url:
            return Resp(json.dumps({"access_token": "t", "expires_in": 7200}).encode())
        assert url == eq.RATE_URL, url
        assert req.headers["Authorization"] == "Bearer t"
        if rate_error:
            raise rate_error
        return Resp(json.dumps(rate_body).encode())
    return urlopen


def test_day_start():
    utc = timezone.utc
    # winter (PST, UTC-8): the day starts 08:00 UTC
    assert eq.day_start(datetime(2026, 12, 4, 6, 58, tzinfo=utc)) == "2026-12-03T08:00:00Z"   # the 12-04 06:58 run: still Dec 3
    assert eq.day_start(datetime(2026, 12, 4, 8, 0, tzinfo=utc)) == "2026-12-04T08:00:00Z"
    assert eq.day_start(datetime(2026, 12, 4, 23, 0, tzinfo=utc)) == "2026-12-04T08:00:00Z"
    # summer (PDT, UTC-7): 07:00 UTC, the old assumption
    assert eq.day_start(datetime(2026, 10, 16, 7, 30, tzinfo=utc)) == "2026-10-16T07:00:00Z"
    assert eq.day_start(datetime(2026, 10, 16, 6, 59, tzinfo=utc)) == "2026-10-15T07:00:00Z"
    # the switch: 2026-11-01 is still summer time until 09:00 UTC (2 AM PDT)
    assert eq.day_start(datetime(2026, 11, 1, 12, 0, tzinfo=utc)) == "2026-11-01T07:00:00Z"
    assert eq.day_start(datetime(2026, 11, 2, 12, 0, tzinfo=utc)) == "2026-11-02T08:00:00Z"
    # the guard compares ISO Z strings as text: commit dates from the GitHub API look like this
    assert "2026-12-04T07:04:33Z" < eq.day_start(datetime(2026, 12, 4, 9, 0, tzinfo=utc))


def test_parse_and_remaining():
    assert eq.parse_rates(RATES) == (0, 5000, "2026-12-04T08:00:00.000Z")
    assert eq.parse_rates(RATES, "buy.browse.item.bulk") == (5000, 5000, "2026-12-04T08:00:00.000Z")
    assert eq.parse_rates({}) is None
    assert eq.parse_rates({"rateLimits": [{"resources": [{"name": "buy.browse", "rates": [{}]}]}]}) is None
    assert eq.remaining(KEYS, fake_urlopen(RATES)) == (0, 5000, "2026-12-04T08:00:00.000Z")
    assert eq.remaining(KEYS, fake_urlopen(rate_error=urllib.error.URLError("down"))) is None
    err = urllib.error.HTTPError(eq.RATE_URL, 500, "x", {}, io.BytesIO(b""))
    assert eq.remaining(KEYS, fake_urlopen(rate_error=err)) is None
    assert eq.remaining(KEYS, fake_urlopen(rate_body={"rateLimits": []})) is None


FAKE_PY = r'''#!/bin/bash
# stands in for python3 in run_ebay_verify.sh: answers the quota call, records the rest
echo "$*" >> "$CALLS"
case "$1 $2" in
  "history/ebay_quota.py remaining") [ -n "$QUOTA_ANSWER" ] && { echo "$QUOTA_ANSWER"; exit 0; }; echo "ebay quota: down" >&2; exit 2 ;;
esac
exit 0
'''


def run_script(quota_answer, budget="4800"):
    """Run a copy of run_ebay_verify.sh with the fake python; (exit code, output, recorded calls)."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "nightly").mkdir()
        shutil.copy(ROOT / "nightly" / "run_ebay_verify.sh", d / "nightly")
        fake = d / "fakepy"
        fake.write_text(FAKE_PY)
        fake.chmod(0o755)
        calls = d / "calls.txt"
        subprocess.run(["git", "init", "-q", str(d)], check=True)   # the script reads git status
        env = {"PATH": os.environ["PATH"], "HOME": str(d), "PYTHON": str(fake), "CALLS": str(calls),
               "QUOTA_ANSWER": quota_answer, "EBAY_BUDGET": budget, "TITLE_CHECK_BUDGET": "0", "NO_COMMIT": "1"}
        p = subprocess.run(["bash", str(d / "nightly" / "run_ebay_verify.sh")], env=env, capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout + p.stderr, calls.read_text().splitlines() if calls.exists() else []


def test_shell_gate():
    # the 12-04 06:58 case: 0 left -> stop before the store pull, nothing asked, exit 0
    code, out, calls = run_script("0 5000 2026-12-04T08:00:00.000Z")
    assert code == 0, out
    assert "has not reset since the last run (0 left" in out, out
    assert calls == ["history/ebay_quota.py remaining"], calls
    # 999 left of a normal day: still not reset (below EBAY_QUOTA_MIN 1000)
    code, out, calls = run_script("999 5000 x")
    assert code == 0 and calls == ["history/ebay_quota.py remaining"], (out, calls)
    # a fresh day: the full budget
    code, out, calls = run_script("5000 5000 x")
    assert code == 0, out
    assert "history/store.py pull" in calls, calls
    assert any(c.startswith("history/ebay_verify.py check") and "--budget 4800" in c for c in calls), calls
    # some spent by a manual run: the budget is capped at what is left
    code, out, calls = run_script("3000 5000 x")
    assert any(c.startswith("history/ebay_verify.py check") and "--budget 3000" in c for c in calls), calls
    # a smoke run (budget 50) needs only 50 left
    code, out, calls = run_script("60 5000 x", budget="50")
    assert any(c.startswith("history/ebay_verify.py check") and "--budget 50" in c for c in calls), calls
    code, out, calls = run_script("40 5000 x", budget="50")
    assert calls == ["history/ebay_quota.py remaining"], calls
    # eBay doesn't say: go ahead as before
    code, out, calls = run_script("")
    assert code == 0, out
    assert "eBay did not say" in out, out
    assert any(c.startswith("history/ebay_verify.py check") and "--budget 4800" in c for c in calls), calls


def test_workflow_guard():
    wf = (ROOT / ".github" / "workflows" / "ebay-verify.yml").read_text()
    assert '"30 8,10,14 * * *"' in wf
    assert 'already_ran.sh "ebay verify " "$(python3 history/ebay_quota.py day-start)"' in wf
    assert "07:00:00Z" not in wf


if __name__ == "__main__":
    test_day_start()
    test_parse_and_remaining()
    test_shell_gate()
    test_workflow_guard()
    print("ebay_quota: all checks passed")
