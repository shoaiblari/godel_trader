"""Download daily OHLCV for the fixed universe from Yahoo Finance and store a
long-format panel at ``sealed_evaluator/data/prices.csv.gz``.

Usage (from the repo root, inside conda env ``g``):

    python -m sealed_evaluator.download_data            # 2010-01-01 .. today
    python -m sealed_evaluator.download_data --end 2026-12-05

Tickers with less than ``--min-coverage`` of the trading days are dropped so
that the panel is close to balanced.  A ``meta.json`` next to the panel records
when the download happened and which tickers survived.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys

import pandas as pd
import yfinance as yf

from .universe import UNIVERSE

DATA_DIR = pathlib.Path(__file__).resolve().parent / "data"
PRICES_PATH = DATA_DIR / "prices.csv.gz"
META_PATH = DATA_DIR / "meta.json"


def download(start: str, end: str, min_coverage: float) -> pd.DataFrame:
    raw = yf.download(UNIVERSE, start=start, end=end, auto_adjust=False,
                      progress=False, group_by="column", threads=True)
    if raw.empty:
        sys.exit("yfinance returned no data")
    # wide (field, ticker) -> long
    raw.index.name = "date"
    long = raw.stack(level=1, future_stack=True).reset_index()
    long = long.rename(columns={"level_1": "ticker", "Ticker": "ticker",
                                "Open": "open", "High": "high", "Low": "low",
                                "Close": "close", "Adj Close": "adj_close",
                                "Volume": "volume"})
    long = long[["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"]]
    long = long.dropna(subset=["close"])
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None)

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
    args = ap.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    panel, dropped, cov = download(args.start, args.end, args.min_coverage)
    panel.to_csv(PRICES_PATH, index=False, compression="gzip")
    meta = {
        "downloaded_at": dt.datetime.now().isoformat(timespec="seconds"),
        "source": f"yfinance {yf.__version__}",
        "start": args.start, "end": args.end,
        "first_date": panel["date"].min().date().isoformat(),
        "last_date": panel["date"].max().date().isoformat(),
        "n_rows": int(len(panel)), "n_dates": int(panel["date"].nunique()),
        "tickers": sorted(panel["ticker"].unique().tolist()),
        "dropped_low_coverage": {t: round(float(cov[t]), 3) for t in dropped},
    }
    META_PATH.write_text(json.dumps(meta, indent=1))
    print(f"wrote {PRICES_PATH}: {meta['n_rows']} rows, {len(meta['tickers'])} tickers, "
          f"{meta['n_dates']} dates {meta['first_date']}..{meta['last_date']}; dropped {dropped}")


if __name__ == "__main__":
    main()
