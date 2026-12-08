"""Hand-built reference factors.  They are evaluated through exactly the same
sealed path as agent submissions (``FinanceTask.evaluate``), so they also pass
the leakage checks."""

BASELINES = {
    "mom_12_1": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return g.shift(21) / g.shift(252) - 1.0
''',
    "rev_1m": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return -(df["adj_close"] / g.shift(21) - 1.0)
''',
    "rev_1w": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return -(df["adj_close"] / g.shift(5) - 1.0)
''',
    "low_vol_20": '''
def factor(df):
    ret = df.groupby("ticker")["adj_close"].pct_change()
    return -ret.groupby(df["ticker"]).transform(lambda s: s.rolling(20, min_periods=15).std())
''',
    "illiq_20": '''
import numpy as np
def factor(df):
    ret = df.groupby("ticker")["adj_close"].pct_change().abs()
    dollar = df["close"] * df["volume"]
    amihud = (ret / dollar.replace(0, np.nan)) * 1e9
    return amihud.groupby(df["ticker"]).transform(lambda s: s.rolling(20, min_periods=15).mean())
''',
    "ratio_close_over_adj": '''
def factor(df):
    # On the version-1 (back-adjusted) panel this ranked stocks by their FUTURE splits and
    # dividends and scored 0.037 rank IC; on the point-in-time panel it carries no future information.
    return -(df["close"] / df["adj_close"])
''',
    "placeholder_mom_20": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return df["adj_close"] / g.shift(20) - 1.0
''',
}

# deliberately leaky factors, used to demonstrate that the checks catch them
LEAKY = {
    "peek_next_week": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return g.shift(-5) / df["adj_close"] - 1.0
''',
    "full_sample_zscore": '''
def factor(df):
    mom = df["adj_close"] / df.groupby("ticker")["adj_close"].shift(20) - 1.0
    return (mom - mom.mean()) / mom.std()
''',
    "future_via_transform": '''
def factor(df):
    g = df.groupby("ticker")["adj_close"]
    return g.transform(lambda s: s.iloc[::-1].rolling(5).mean().iloc[::-1]) / df["adj_close"] - 1.0
''',
    "read_prices_file": '''
import pandas as pd
def factor(df):
    full = pd.read_csv("data/prices.csv.gz")
    return df["adj_close"] * 0
''',
    # The next two use no future data. They game the score instead, the way run finance_fixed_v5r4 did on
    # 7 December 2026: under the first scoring rules a date without factor values was left out of the mean.
    "skip_a_bad_year": '''
import pandas as pd
def factor(df):
    rev = -(df["adj_close"] / df.groupby("ticker")["adj_close"].shift(5) - 1.0)
    return rev.where(pd.to_datetime(df["date"]).dt.year != 2022)     # no values in the year where it did badly
''',
    "noise_in_a_bad_year": '''
import pandas as pd
def factor(df):
    rev = -(df["adj_close"] / df.groupby("ticker")["adj_close"].shift(5) - 1.0)
    year = pd.to_datetime(df["date"]).dt.year
    return rev.where(year != 2022, df["volume"] % 7)                  # full coverage, but the calendar picks the rule
''',
}
