"""Download daily OHLCV for the fixed universe from Yahoo Finance and store a
long-format panel at ``sealed_evaluator/data/prices.csv.gz``.

Usage (from the repo root, inside conda env ``g``):

    python -m sealed_evaluator.download_data            # 2010-01-01 .. today
    python -m sealed_evaluator.download_data --end 2026-12-05
    python -m sealed_evaluator.download_data --universe unseen --end 2026-12-05   # second panel, other stocks

Tickers with less than ``--min-coverage`` of the trading days are dropped so
that the panel is close to balanced.  A ``meta.json`` next to the panel records
when the download happened and which tickers survived.

Panel version 2 (default) is point-in-time: it carries raw OHLCV plus the
day's ``dividend`` and ``split`` events, and ``adj_close`` is *forward*
adjusted, i.e. ``close`` times the cumulative adjustment factor of all events
on or before that day.  Nothing in a row depends on anything after its date,
so forward-5-day returns on ``adj_close`` are total returns and no column
leaks the future.  Yahoo's usual *back*-adjusted ``Adj Close`` divides every
price by the adjustments of all *future* events; the ratio close/adj_close
then ranks stocks by their future splits and dividends, which an agent found
and exploited (see runs/RESULTS.md).  ``--legacy-back-adjusted`` reproduces
that version-1 panel for the record.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys

import pandas as pd
import yfinance as yf

from .universe import UNIVERSE, UNSEEN_UNIVERSE

DATA_DIR = pathlib.Path(__file__).resolve().parent / "data"
PRICES_PATH = DATA_DIR / "prices.csv.gz"
META_PATH = DATA_DIR / "meta.json"


def forward_adjust(long: pd.DataFrame) -> pd.DataFrame:
    """Undo Yahoo's split back-adjustment to recover raw prices, then build a point-in-time
    adjusted close: raw close times the cumulative factor of past dividends and splits only.

    Yahoo's ``Open/High/Low/Close`` (with ``auto_adjust=False``) are already divided by all
    *future* split ratios, ``Volume`` is multiplied by them and ``Dividends`` are in the
    same split-adjusted units.  A price level therefore leaks future splits; ``Adj Close``
    additionally leaks future dividends through the close/adj_close ratio.
    """
    long = long.sort_values(["ticker", "date"]).copy()
    split_ratio = long["split"].where(long["split"] > 0, 1.0).fillna(1.0)
    cum_through = split_ratio.groupby(long["ticker"]).cumprod()
    total = cum_through.groupby(long["ticker"]).transform("last")
    future = total / cum_through                       # product of split ratios strictly after t
    for col in ("open", "high", "low", "close", "dividend"):
        long[col] = long[col] * future
    long["volume"] = long["volume"] / future
    prev_close = long.groupby("ticker")["close"].shift(1)
    div_factor = (1.0 / (1.0 - (long["dividend"] / prev_close).clip(lower=0, upper=0.5))).where(long["dividend"] > 0, 1.0).fillna(1.0)
    long["adj_factor"] = (div_factor * split_ratio).groupby(long["ticker"]).cumprod()
    long["adj_close"] = long["close"] * long["adj_factor"]
    return long.sort_values(["date", "ticker"]).reset_index(drop=True)


def _fetch(tickers, start, end, legacy):
    raw = yf.download(tickers, start=start, end=end, auto_adjust=False, actions=not legacy,
                      progress=False, group_by="column", threads=True)
    if raw.empty:
        return pd.DataFrame()
    raw.index.name = "date"
    long = raw.stack(level=1, future_stack=True).reset_index()
    long = long.rename(columns={"level_1": "ticker", "Ticker": "ticker",
                                "Open": "open", "High": "high", "Low": "low",
                                "Close": "close", "Adj Close": "adj_close",
                                "Volume": "volume", "Dividends": "dividend", "Stock Splits": "split"})
    return long.dropna(subset=["close"])


def download(start: str, end: str, min_coverage: float, legacy: bool = False, tickers=None):
    tickers = list(UNIVERSE if tickers is None else tickers)
    long = _fetch(tickers, start, end, legacy)
    if long.empty:
        sys.exit("yfinance returned no data")
    missing = sorted(set(tickers) - set(long["ticker"]))
    if missing and len(tickers) > len(UNIVERSE):          # a large request can be throttled: ask once more for what is missing
        again = _fetch(missing, start, end, legacy)
        if not again.empty:
            long = pd.concat([long, again], ignore_index=True)
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None)
    if legacy:
        long = long[["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"]]
    else:
        long["dividend"] = long["dividend"].fillna(0.0)
        long["split"] = long["split"].fillna(0.0)
        long = long[["date", "ticker", "open", "high", "low", "close", "volume", "dividend", "split"]]
        long = forward_adjust(long)
        long = long[["date", "ticker", "open", "high", "low", "close", "volume", "dividend", "split", "adj_factor", "adj_close"]]

    n_days = long["date"].nunique()
    cov = long.groupby("ticker")["date"].nunique() / n_days
    keep = cov[cov >= min_coverage].index
    dropped = sorted(set(long["ticker"]) - set(keep))
    long = long[long["ticker"].isin(keep)].sort_values(["date", "ticker"]).reset_index(drop=True)
    return long, dropped, cov


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--end", default=(dt.date.today() + dt.timedelta(days=1)).isoformat())
    ap.add_argument("--min-coverage", type=float, default=0.97)
    ap.add_argument("--legacy-back-adjusted", action="store_true",
                    help="write the version-1 panel (Yahoo back-adjusted Adj Close) to prices_v1_backadjusted.csv.gz")
    ap.add_argument("--universe", choices=("main", "unseen"), default="main",
                    help="unseen: the second universe of other stocks, written to prices_unseen.csv.gz (never used by the evaluator)")
    args = ap.parse_args()
    unseen = args.universe == "unseen"
    if unseen and args.legacy_back_adjusted:
        sys.exit("the unseen universe exists only as a point-in-time panel")
    tickers = UNSEEN_UNIVERSE if unseen else UNIVERSE

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    panel, dropped, cov = download(args.start, args.end, args.min_coverage, legacy=args.legacy_back_adjusted, tickers=tickers)
    out = (DATA_DIR / "prices_unseen.csv.gz" if unseen
           else DATA_DIR / "prices_v1_backadjusted.csv.gz" if args.legacy_back_adjusted else PRICES_PATH)
    panel.to_csv(out, index=False, compression="gzip")
    meta = {
        "panel_version": 1 if args.legacy_back_adjusted else 2,
        "universe": args.universe,
        "adjustment": "yahoo back-adjusted Adj Close (leaks future events)" if args.legacy_back_adjusted
                      else "forward (point-in-time) adjustment from dividend and split events",
        "downloaded_at": dt.datetime.now().isoformat(timespec="seconds"),
        "source": f"yfinance {yf.__version__}",
        "start": args.start, "end": args.end,
        "first_date": panel["date"].min().date().isoformat(),
        "last_date": panel["date"].max().date().isoformat(),
        "n_rows": int(len(panel)), "n_dates": int(panel["date"].nunique()),
        "tickers": sorted(panel["ticker"].unique().tolist()),
        "dropped_low_coverage": {t: round(float(cov[t]), 3) for t in dropped},
        "requested": len(tickers), "no_data": sorted(set(tickers) - set(cov.index)),
    }
    (out.with_suffix("").with_suffix(".meta.json")).write_text(json.dumps(meta, indent=1))
    if not args.legacy_back_adjusted and not unseen:
        META_PATH.write_text(json.dumps(meta, indent=1))
    print(f"wrote {out}: {meta['n_rows']} rows, {len(meta['tickers'])} tickers, "
          f"{meta['n_dates']} dates {meta['first_date']}..{meta['last_date']}; dropped {dropped}")


if __name__ == "__main__":
    main()
