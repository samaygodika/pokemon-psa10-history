#!/usr/bin/env python3
"""The PSA grade an eBay sale's own URL names (2026-12-05, Sid on PR #1: "989 PSA 8 sales titled PSA 9.
Can you re-check those?").

alt.xyz attaches eBay sales to a card record and a grade by text, and it sometimes picks the wrong
grade: a sale whose title says "PSA 9" stored as a PSA 8 sale (in one such sale the title's only "8"
is the card number). eBay item links from about 2021 to 2024 still carry the listing's title as a
slug, `ebay.com/itm/<Title-Words-PSA-9-Mint>/<item id>`; newer links are only the number. So for
those older sales the grade can be checked without asking eBay.

    wrong_grade(url, grade) -> True when the slug names exactly one PSA grade and it is not `grade`

A sale it says True for gets the status WRONG_GRADE in metrics.load_sales and all_grades.load_sales:
treated like REMOVED / FLAGGED (metrics.NOT_LISTED), so it is out of every clean figure and never a
card's newest listed sale, and recent_sales/ still lists it with that status. Everything else is
left alone: a slug with no PSA grade, or with two different ones ("PSA 9 and PSA 10 lot"), or a link
with no slug.

How a slug is read: the words after "psa" (or a fused "psa9"), skipping up to three grade words
(gem, mint, mt, nm, near, ex, vg, graded ...), must be a whole number 1-10. Slugs have no dots, so
"PSA-8-5" is PSA 8.5 or PSA 8 followed by a card number 5: both are allowed, so neither a PSA 8 nor a
PSA 8.5 sale is held on it. A grade that is the slug's last word may have been cut short ("PSA-1" of
"PSA-10"), so it allows the longer reading too. "Mint-9-PSA-3-70" names two grades (the 9 before "psa",
the 3 after it), so it holds nothing. "PSA 1st Edition" names no grade. Standard library only."""
import re

SLUG_RX = re.compile(r"ebay\.[a-z.]+/itm/([^/?#]*[a-z][^/?#]*)/\d+", re.I)
QUALIFIERS = {"gem", "gm", "mint", "mt", "nm", "near", "ex", "vg", "graded", "grade", "pristine", "good", "fair",
              "poor", "pr", "fr", "gd", "vg-ex", "exmt", "nmmt"}
PRE_WORDS = {"gem", "gm", "mint", "mt", "nm"}
FUSED_RX = re.compile(r"psa(10|[1-9])")


def short(grade):
    """'10.0' -> 10.0 as a float; '8.5' -> 8.5."""
    try:
        return float(grade)
    except (TypeError, ValueError):
        return None


def slug_mentions(url):
    """Each PSA grade the URL's slug names, as a frozenset of the grades it can mean ({9.0}, or
    {8.0, 8.5} for "PSA-8-5"). [] when there is no slug or it names none."""
    m = SLUG_RX.search(url or "")
    if not m:
        return []
    toks = [t for t in re.split(r"[^a-z0-9]+", m.group(1).lower()) if t]
    out = []
    for i, t in enumerate(toks):
        j = None
        f = FUSED_RX.fullmatch(t)
        if f:
            g, j = int(f.group(1)), i + 1
        elif t == "psa":
            k = i + 1
            while k < len(toks) and k - i <= 3 and toks[k] in QUALIFIERS:
                k += 1
            if k < len(toks) and toks[k].isdigit() and 1 <= int(toks[k]) <= 10 and not toks[k].startswith("0"):
                g, j = int(toks[k]), k + 1
        if j is None:
            continue
        cands = {float(g)}
        if g < 10 and j < len(toks) and toks[j] == "5":
            cands.add(g + 0.5)
        if j == len(toks):                    # the slug's last word: eBay may have cut "PSA-10" to "PSA-1", "PSA-8-5" to "PSA-8"
            cands |= {10.0} if g == 1 else ({g + 0.5} if g < 10 else set())
        out.append(frozenset(cands))
        if t == "psa" and i >= 2 and toks[i - 2] in PRE_WORDS and toks[i - 1].isdigit() and 1 <= int(toks[i - 1]) <= 10:
            out.append(frozenset({float(toks[i - 1])}))   # "Mint-9-PSA-3-70": the grade before "psa", the card number after it
    return out


def wrong_grade(url, grade):
    """True when the slug's mentions all agree on a grade (they share one: "PSA-9 ... PSA-9-5" shares 9) and
    the sale's grade is not one any of them can mean. Two mentions with nothing in common ("PSA 9 and PSA 10
    lot", "Mint-9-PSA-3-70") hold nothing."""
    if not url or "psa" not in url.lower():   # fast path: most links are number-only (wrong_grade runs on every stored sale)
        return False
    ms = slug_mentions(url)
    g = short(grade)
    if not ms or g is None or not frozenset.intersection(*ms):
        return False
    return g not in frozenset.union(*ms)


WRONG_GRADE = "WRONG_GRADE"   # the status metrics.py / all_grades.py give such a sale
