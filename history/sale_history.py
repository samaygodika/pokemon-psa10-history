#!/usr/bin/env python3
"""Every PSA sale of every card at every grade, with the outlier filter's verdict (2026-11-28, Sid on
PR #1: his jump check judges the rises, our filter's low-side holds the drops, so he needs the sales
our filter holds back, marked, rather than left out as in latest/clean_sales/).

    python3 history/sale_history.py build [--out DIR]      # the shards + manifest.json into DIR
    python3 history/sale_history.py publish [--force]      # build, then the next generation on the release
    python3 history/sale_history.py status                 # the pointer on the release

What it holds. One row per sale in the store at PSA 1, 1.5, ... 9, 10 (POP_GRADES without Authentic):
every status, so not paid / relisted / pending / listing-price / REMOVED / FLAGGED sales are in with
their `status`; the second copy of a PWCC lot listed under both PWCC hosts, and the "ok" copies of a
Fanatics Buy Now sale alt.xyz listed twice (metrics.drop_buy_now_twins, 2026-12-01), are left out, as everywhere.
Columns (all_grades/sales.csv's, with a different `outlier`):

    asset_id, grade (10.0, 9.0, 8.5 ...), date, price, source, sale_type, status, outlier, url

`outlier` is blank for a sale the filter accepts, `high` / `low` for a completed sale it holds back
on that side and never saw confirmed (history/metrics.drop_outliers, the same run cards.csv's
clean prices come from), and blank for every sale that is not completed (the filter never sees
those). NOT the 0/1 of recent_sales/ and all_grades/sales.csv. `url` as in recent_sales/ (eBay item
links carry ?nordt=true). Rows are sorted by asset_id, grade (10 first), date, price.

Where it lives. Too big for git (5.4M sales, ~800 MB of CSV), so like the history store it goes to a
GitHub release of this repo, tagged `sale-history`: one gzip tarball per generation,
`sale-history-<UTC stamp>-g<N>.tar.gz`, holding sale_history/<xx>.csv (sharded by the first two
characters of asset_id, like recent_sales/) and sale_history/manifest.json (columns, sha256 / bytes /
rows per shard). A small pointer asset, `sale-history.json`, names the current generation:

    https://github.com/<repo>/releases/download/sale-history/sale-history.json
    {"generation", "asset", "url", "sha256", "bytes", "built_at", "data_date", "rows", "cards", "shards",
     "columns", "store_content"}

A reader fetches the pointer, then the tarball it names, and checks its sha256. publish uploads the
new tarball under its own name first and replaces the pointer after, so the pointer never names a
half-uploaded file; the previous generation stays on the release (SALE_HISTORY_KEEP = 2), so a reader
halfway through downloading it is not cut off. Without a pulled store it does nothing, and it refuses a build
with under 90% of the current generation's rows. publish does nothing when the store and
history/flagged_sales.csv are what the pointer's generation was built from (`store_content`), so only
the runs that add sales (the nightly, the weekly) make a generation, not the listings refreshes.

Env: STORE_BACKEND / STORE_REPO / STORE_UPLOAD_TRIES / STORE_RETRY_WAIT as for history/store.py;
     SALE_HISTORY_TAG (sale-history), SALE_HISTORY_KEEP (2)."""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import tarfile
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import all_grades   # noqa: E402
import manifest     # noqa: E402
import metrics      # noqa: E402
import store        # noqa: E402

COLS = ["asset_id", "grade", "date", "price", "source", "sale_type", "status", "outlier", "url"]
GRADES = all_grades.GRADES                     # 1.0 .. 10.0
DIRNAME = "sale_history"
POINTER = "sale-history.json"
ASSET_RX = re.compile(r"^sale-history-(\d{4}-\d{2}-\d{2}T\d{4}Z)-g(\d+)\.tar\.gz$")
GZIP_LEVEL = 6                    # 825 MB of CSV -> ~104 MB
MIN_ROWS_SHARE = 0.9              # a build with fewer rows than this share of the current generation is refused
DEFAULT_OUT = HERE.parent / "snapshots" / "sale_history"


def log(msg):
    print(f"sale_history: {msg}", file=sys.stderr, flush=True)


def card_rows(aid, grade, raw, clean, held_high):
    """The rows of one card at one grade. raw = clean_grade's raw sales (date, price, source, sale_type,
    status, url), PWCC mirror copies and Buy Now twins already out; clean = the accepted sales; held_high = the completed
    sales still held back above the band. A held sale that is not a held high is a held low."""
    clean_keys = {(t[0], t[1]) for t in clean}
    high_keys = {(t[0], t[1]) for t in held_high}
    out = []
    for sd, price, src, stype, status, url in sorted(raw, key=lambda t: (t[0], t[1])):
        outlier = ""
        if status == "ok" and (sd, price) not in clean_keys:
            outlier = "high" if (sd, price) in high_keys else "low"
        out.append([aid, grade, sd.isoformat(), metrics.fmt(price), src, stype, status, outlier, metrics.sale_link(url)])
    return out


def build(history=HERE, out=DEFAULT_OUT):
    """Write out/<xx>.csv + out/manifest.json from the store. Returns the counts."""
    out = Path(out)
    by_grade = all_grades.load_sales(history, None, GRADES)
    shards = defaultdict(list)
    cards, n_out = set(), {"high": 0, "low": 0}
    for g in sorted(GRADES, key=float, reverse=True):
        clean_by, _, _, raw_by, held_high, _ = by_grade[g]
        for aid, raw in raw_by.items():
            if not raw:
                continue
            rows = card_rows(aid, g, raw, clean_by.get(aid, []), held_high.get(aid, []))
            for r in rows:
                if r[7]:
                    n_out[r[7]] += 1
            shards[aid[:2]].append(rows)
            cards.add(aid)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.csv"):
        old.unlink()
    n = 0
    order = {g: i for i, g in enumerate(sorted(GRADES, key=float, reverse=True))}
    for shard, groups in sorted(shards.items()):
        groups.sort(key=lambda rows: (rows[0][0], order[rows[0][1]]))
        with open(out / f"{shard}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for rows in groups:
                w.writerows(rows)
                n += len(rows)
    man = manifest.write_shard_manifest(out)
    stats = {"rows": n, "cards": len(cards), "shards": len(man["shards"]), "held_high": n_out["high"], "held_low": n_out["low"]}
    log(f"built {n:,} sales of {len(cards):,} cards in {len(man['shards'])} shards ({n_out['high']:,} held high, {n_out['low']:,} held low) -> {out}")
    return stats


def store_content(history=HERE):
    """What a generation is built from: the store's content hash plus history/flagged_sales.csv."""
    h = hashlib.sha256(store.content_hash(history).encode())
    flags = Path(history) / "flagged_sales.csv"
    if flags.exists():
        h.update(flags.read_bytes())
    return h.hexdigest()


def data_date(history=HERE):
    p = Path(history).parent / "latest" / "summary.json"
    try:
        return json.loads(p.read_text()).get("data_date", "")
    except (OSError, ValueError):
        return ""


class Config(store.Config):
    def __init__(self, env=None):
        env = os.environ if env is None else env
        super().__init__(env)
        self.tag = env.get("SALE_HISTORY_TAG", "sale-history")
        self.keep = max(1, int(env.get("SALE_HISTORY_KEEP", "2")))

    def backend(self):
        b = super().backend()
        if isinstance(b, store.GhBackend):
            b.ensure_release = lambda: ensure_gh_release(b)
        return b


def ensure_gh_release(b):
    if b.release_exists():
        return
    log(f"creating release {b.tag!r} on {b.repo}")
    b._gh("release", "create", b.tag, "--title", "sale history (every PSA sale, outliers marked)", "--latest=false",
          "--notes", "Every PSA sale of every card at every grade, with the outlier filter's verdict "
          f"(high / low). {POINTER} names the current tarball; written nightly by history/sale_history.py. "
          "The tag itself means nothing.")


def generations(backend):
    """[(generation, stamp, name)] of the complete tarballs on the release, newest first."""
    out = []
    for a in backend.assets():
        m = ASSET_RX.match(a["name"])
        if m and a.get("state", "uploaded") == "uploaded":
            out.append((int(m.group(2)), m.group(1), a["name"]))
    return sorted(out, reverse=True)


def read_pointer(backend):
    if not any(a["name"] == POINTER for a in backend.assets()):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / POINTER
        backend.download(POINTER, p)
        return json.loads(p.read_text())


def asset_url(cfg, name):
    return f"https://github.com/{cfg.repo}/releases/download/{cfg.tag}/{name}"


def publish(cfg, history=HERE, force=False, workdir=None):
    """Build and upload the next generation unless the store is unchanged since the current one.
    Returns the pointer now on the release."""
    if cfg.mode == "local":
        log("STORE_MODE=local: nothing published")
        return None
    if not store.has_store(Path(history)):
        log(f"no store under {history} (history/store.py pull first): nothing published")
        return None
    backend = cfg.backend()
    backend.ensure_release()
    ptr = read_pointer(backend)
    content = store_content(history)
    if ptr and ptr.get("store_content") == content and not force:
        log(f"store unchanged since generation {ptr['generation']}: nothing to publish")
        return ptr
    gens = generations(backend)
    gen = max([g for g, _, _ in gens] + [ptr["generation"] if ptr else 0]) + 1
    name = f"sale-history-{store.stamp_now()}-g{gen}.tar.gz"
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        tmp = Path(tmp)
        stats = build(history, tmp / DIRNAME)
        if ptr and stats["rows"] < MIN_ROWS_SHARE * ptr.get("rows", 0):
            raise store.StoreError(f"refusing to publish {stats['rows']:,} sales: generation {ptr['generation']} has "
                                   f"{ptr['rows']:,} and the store only grows")
        tarball = tmp / name
        with tarfile.open(tarball, "w:gz", compresslevel=GZIP_LEVEL) as tar:
            for p in sorted((tmp / DIRNAME).iterdir()):
                tar.add(p, arcname=f"{DIRNAME}/{p.name}")
        sha = store.file_sha256(tarball)
        size = tarball.stat().st_size
        log(f"uploading {name} ({size / 1e6:.0f} MB)")
        store.upload_retrying(cfg, backend, tarball)
        new_ptr = {"generation": gen, "asset": name, "url": asset_url(cfg, name), "sha256": sha, "bytes": size,
                   "built_at": store.now_iso(), "data_date": data_date(history), **stats, "columns": COLS,
                   "store_content": content}
        pp = tmp / POINTER
        pp.write_text(json.dumps(new_ptr, indent=1) + "\n")
        store.upload_retrying(cfg, backend, pp, clobber=True)
    log(f"generation {gen} is current: {asset_url(cfg, POINTER)}")
    for g, _, old in generations(backend)[cfg.keep:]:
        try:
            backend.delete(old)
            log(f"pruned generation {g} ({old})")
        except store.StoreError as e:
            log(f"WARNING: could not prune {old}: {e}")
    return new_ptr


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p = sub.add_parser("publish")
    p.add_argument("--force", action="store_true", help="publish even when the store is unchanged")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(json.dumps(build(HERE, a.out)))
        return 0
    cfg = Config()
    try:
        if a.cmd == "publish":
            publish(cfg, HERE, force=a.force)
        else:
            ptr = read_pointer(cfg.backend())
            print(json.dumps(ptr, indent=1) if ptr else "no pointer on the release")
    except store.StoreError as e:
        log(f"ERROR: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
