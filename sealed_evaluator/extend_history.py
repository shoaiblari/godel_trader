"""Build panel version 3: the stocks of the version-2 panel, with their prices back to 1995.

    python -m sealed_evaluator.extend_history --universe main     ->  data/prices_v3.csv.gz
    python -m sealed_evaluator.extend_history --universe unseen   ->  data/prices_unseen_v3.csv.gz

Version 2 (``download_data.py``) starts in 2010.  Version 3 gives the agents a longer development window (1995 to
2015) and leaves everything the scores depend on unchanged:

* the tickers are exactly those of the version-2 panel of the same universe; the coverage rule is not applied
  again, so a stock that was listed after 1995 has rows from its first trading day on;
* the download and the forward (point-in-time) adjustment are the code of ``download_data.py``;
* from the first date of version 2 on, every raw column (open, high, low, close, volume, dividend, split) is
  copied from version 2, because Yahoo revises a few volume figures between downloads.  ``adj_factor`` and
  ``adj_close`` continue from each stock's first row in 1995 or later, so from 2010 on they equal the version-2
  values times a constant per stock, and every return computed from them is the same.

The script then checks this (``--check`` runs the checks alone): rows from 2010 on are the same set, raw columns
equal, daily returns of ``adj_close`` equal to 1e-8.  ``finance_task.py`` reads version 3 with ``GT_PANEL=3``.
"""
import argparse
import datetime as dt
import json
import sys

import numpy as np
import pandas as pd

from . import download_data as D

RAW = ["open", "high", "low", "close", "volume", "dividend", "split"]
START = "1995-01-01"
FILES = {"main": ("prices.csv.gz", "prices.meta.json", "prices_v3"),
         "unseen": ("prices_unseen.csv.gz", "prices_unseen.meta.json", "prices_unseen_v3")}


def build(universe: str):
    import yfinance as yf
    old_name, old_meta_name, stem = FILES[universe]
    old_meta = json.loads((D.DATA_DIR / old_meta_name).read_text())
    tickers, end = old_meta["tickers"], old_meta["end"]
    long = D._fetch(tickers, START, end, False)
    for _ in range(3):                                   # a large request can come back short: ask again for what is missing
        missing = sorted(set(tickers) - set(long["ticker"]))
        if not missing:
            break
        again = D._fetch(missing, START, end, False)
        if not again.empty:
            long = pd.concat([long, again], ignore_index=True)
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None)
    long["dividend"] = long["dividend"].fillna(0.0)
    long["split"] = long["split"].fillna(0.0)
    long = D.forward_adjust(long[["date", "ticker"] + RAW])
    old = pd.read_csv(D.DATA_DIR / old_name, parse_dates=["date"])
    m = long.merge(old[["date", "ticker"] + RAW], on=["date", "ticker"], how="left", suffixes=("", "_v2"))
    late = m["date"] >= old["date"].min()
    if not (len(m) == len(long) and m.loc[late, "close_v2"].notna().all() and int(late.sum()) == len(old)):
        sys.exit("the new download and the version-2 panel do not hold the same rows from 2010 on")
    replaced = {}
    for c in RAW:
        a, b = m.loc[late, c].to_numpy(float), m.loc[late, c + "_v2"].to_numpy(float)
        n = int((~np.isclose(a, b, rtol=1e-9, atol=1e-12, equal_nan=True)).sum())
        if n:
            replaced[c] = n
        m.loc[late, c] = m.loc[late, c + "_v2"]
    m["adj_close"] = m["close"] * m["adj_factor"]
    out = m[["date", "ticker"] + RAW + ["adj_factor", "adj_close"]].sort_values(["date", "ticker"]).reset_index(drop=True)
    out.to_csv(D.DATA_DIR / f"{stem}.csv.gz", index=False, compression="gzip")
    first = out.groupby("ticker")["date"].min()
    meta = {"panel_version": 3, "universe": universe,
            "adjustment": "forward (point-in-time) adjustment from dividend and split events",
            "downloaded_at": dt.datetime.now().isoformat(timespec="seconds"), "source": f"yfinance {yf.__version__}",
            "start": START, "end": end, "first_date": out["date"].min().date().isoformat(),
            "last_date": out["date"].max().date().isoformat(), "n_rows": int(len(out)), "n_dates": int(out["date"].nunique()),
            "tickers": sorted(out["ticker"].unique().tolist()), "requested": len(tickers),
            "no_data": sorted(set(tickers) - set(out["ticker"])),
            "tickers_from": "the version-2 panel of the same universe; no coverage rule applied again",
            "first_date_by_ticker_after_start": {t: d.date().isoformat() for t, d in first.items() if d > pd.Timestamp("1995-01-10")},
            "from_2010_on": "every raw column is copied from the version-2 panel; adj_factor and adj_close continue from the "
                            "first row of each stock, so they equal the version-2 values times a constant per stock",
            "raw_values_replaced_by_version_2": replaced}
    (D.DATA_DIR / f"{stem}.meta.json").write_text(json.dumps(meta, indent=1))
    print(f"wrote {stem}.csv.gz: {len(out)} rows, {len(meta['tickers'])} tickers, {meta['first_date']}..{meta['last_date']}; "
          f"values replaced by version 2: {replaced or 'none'}")


def check(universe: str) -> bool:
    old_name, _, stem = FILES[universe]
    new = pd.read_csv(D.DATA_DIR / f"{stem}.csv.gz", parse_dates=["date"])
    old = pd.read_csv(D.DATA_DIR / old_name, parse_dates=["date"])
    m = old.merge(new, on=["date", "ticker"], how="outer", suffixes=("_old", "_new"), indicator=True)
    late = m[m["date"] >= old["date"].min()]
    ok = bool((late["_merge"] == "both").all())
    print(f"rows from {old['date'].min().date()} on: {len(late)}, in both panels: {int((late['_merge'] == 'both').sum())}")
    both = late[late["_merge"] == "both"]
    for c in RAW:
        bad = int((~np.isclose(both[c + "_old"].to_numpy(float), both[c + "_new"].to_numpy(float), rtol=1e-9, atol=1e-12, equal_nan=True)).sum())
        ok &= bad == 0
        print(f"  {c:8} differs in {bad} rows")
    ret_old = old.pivot(index="date", columns="ticker", values="adj_close").pct_change(fill_method=None)
    ret_new = new[new["date"] >= old["date"].min() - pd.Timedelta(days=10)].pivot(index="date", columns="ticker", values="adj_close") \
        .pct_change(fill_method=None).reindex(index=ret_old.index, columns=ret_old.columns)
    worst = float(np.nanmax((ret_old - ret_new).abs().to_numpy()))
    ok &= worst < 1e-8
    print(f"  daily returns of adj_close from 2010 on: largest difference {worst:.1e}")
    prices = new.pivot(index="date", columns="ticker", values="adj_close")
    gaps = int(prices.apply(lambda s: s.loc[s.first_valid_index():].isna().sum()).sum())
    print(f"  version 3: {len(new)} rows, {new['ticker'].nunique()} tickers, {new['date'].min().date()}..{new['date'].max().date()}; "
          f"missing days after a stock's first day: {gaps}; stocks with a price in 1995: {int(prices[prices.index.year == 1995].notna().any().sum())}")
    print("OK" if ok else "FAILED")
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--universe", choices=["main", "unseen"], default="main")
    ap.add_argument("--check", action="store_true", help="only compare the existing version-3 file with version 2")
    a = ap.parse_args()
    if not a.check:
        build(a.universe)
    sys.exit(0 if check(a.universe) else 1)
