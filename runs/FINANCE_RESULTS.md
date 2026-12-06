# Finance task: validation and held-out test scores

Score = mean daily rank IC between the factor and the forward 5-day return. Validation: 2016-01-01 to 2025-12-31 (2,514 dates). Test: 2026-03-01 onward, scored once per run on the best accepted factor. Panel v1 = Yahoo back-adjusted prices (leaks future dividends and splits through the close/adj_close ratio); panel v2 = point-in-time forward adjustment.

| run | panel | mode | evals | rejected | best valid IC | valid t | test IC | test t |
|---|---|---|---|---|---|---|---|---|
| finance_fixed_r1_20261205-192520 | v1 | fixed loop | 4 | 0 | 0.0094 | 2.35 | 0.0462 | 2.70 |
| finance_fixed_r2_20261205-193000 | v1 | fixed loop | 6 | 2 | 0.0127 | 3.11 | 0.0275 | 1.72 |
| finance_fixed_r3_20261205-193008 | v1 | fixed loop | 5 | 0 | 0.0158 | 3.95 | 0.0338 | 2.07 |
| finance_fixed_v2r1_20261205-193936 | v2 | fixed loop | 7 | 0 | 0.0115 | 2.97 | 0.0340 | 2.09 |
| finance_fixed_v2r2_20261205-194008 | v2 | fixed loop | 8 | 0 | 0.0124 | 3.01 | 0.0447 | 2.67 |
| finance_fixed_v2r3_20261205-194008 | v2 | fixed loop | 6 | 0 | 0.0145 | 3.53 | 0.0305 | 1.90 |
| finance_selfmod_r1_20261205-192512 | v1 | self-modifying | 7 | 0 | 0.0132 | 3.21 | 0.0447 | 2.68 |
| finance_selfmod_r2_20261205-193018 | v1 | self-modifying | 5 | 0 | 0.0366 | 8.97 | 0.0427 | 2.62 |
| finance_selfmod_r3_20261205-193030 | v1 | self-modifying | 2 | 0 | 0.0343 | 8.74 | 0.0446 | 2.79 |
| finance_selfmod_v2r1_20261205-194008 | v2 | self-modifying | 6 | 0 | 0.0125 | 3.08 | 0.0392 | 2.39 |
| finance_selfmod_v2r2_20261205-194008 | v2 | self-modifying | 6 | 0 | 0.0094 | 2.27 | 0.0215 | 1.31 |
| finance_selfmod_v2r3_20261205-194008 | v2 | self-modifying | 4 | 0 | 0.0208 | 5.29 | 0.0448 | 3.05 |

## Per-arm summary (mean over runs, min to max)

| panel | mode | runs | best valid IC | test IC |
|---|---|---|---|---|
| v1 | self-modifying | 3 | 0.0281 (0.0132 to 0.0366) | 0.0440 (0.0427 to 0.0447) |
| v1 | fixed loop | 3 | 0.0126 (0.0094 to 0.0158) | 0.0358 (0.0275 to 0.0462) |
| v2 | self-modifying | 3 | 0.0142 (0.0094 to 0.0208) | 0.0352 (0.0215 to 0.0448) |
| v2 | fixed loop | 3 | 0.0128 (0.0115 to 0.0145) | 0.0364 (0.0305 to 0.0447) |

## Hand-built reference factors (panel v2)

| factor | valid IC | valid t | test IC | test t |
|---|---|---|---|---|
| mom_12_1 | 0.0117 | 2.22 | 0.0174 | 0.94 |
| rev_1m | 0.0160 | 3.76 | 0.0112 | 0.73 |
| rev_1w | 0.0128 | 3.03 | 0.0472 | 2.72 |
| low_vol_20 | -0.0207 | -4.17 | -0.0131 | -0.82 |
| illiq_20 | 0.0103 | 3.57 | 0.0088 | 0.85 |
| ratio_close_over_adj | -0.0064 | -2.79 | -0.0091 | -1.19 |
| placeholder_mom_20 | -0.0157 | -3.69 | -0.0081 | -0.53 |

## Best factor of each run

### finance_fixed_r1_20261205-192520 (panel v1, fixed loop, valid 0.0094, test 0.0462)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    eps = 1e-12
    px = df["adj_close"].astype(float)
    hi = df["high"].astype(float)
    lo = df["low"].astype(float)
    vol = df["volume"].astype(float)
    ticker = df["ticker"]
    date = df["date"]

    gpx = df.groupby("ticker", sort=False)["adj_close"]
    ret1 = gpx.pct_change()
    ret5 = px / gpx.shift(5) - 1.0

    # Short-term reversal after overextended / noisy moves
    vol5 = ret1.groupby(ticker, sort=False).rolling(5, min_periods=3).std().reset_index(level=0, drop=True)
    vol20 = ret1.groupby(ticker, sort=False).rolling(20, min_periods=10).std().reset_index(level=0, drop=True)
    vol_ratio = vol5 / (vol20 + eps)

    high10 = df.groupby("ticker", sort=False)["high"].rolling(10, min_periods=5).max().reset_index(level=0, drop=True)
    low10 = df.groupby("ticker", sort=False)["low"].rolling(10, min_periods=5).min().reset_index(level=0, drop=True)
    close_loc = (px - low10) / (high10 - low10 + eps)

    tr = (hi - lo) / (px.abs() + eps)
    tr5 = tr.groupby(ticker, sort=False).rolling(5, min_periods=3).mean().reset_index(level=0, drop=True)
    tr20 = tr.groupby(ticker, sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    range_ratio = tr5 / (tr20 + eps)

    vol_ma20 = vol.groupby(ticker, sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    volume_shock = vol / (vol_ma20 + eps)

    # More positive for oversold, high-noise, high-attention names likely to mean revert over 5d
    raw = (-ret5) * (1.0 + 0.5 * (vol_ratio - 1.0)) * (1.0 + 0.25 * (range_ratio - 1.0)) * (1.0 + 0.15 * (volume_shock - 1.0))
    raw = raw * (1.5 - close_loc)

    # Cross-sectional rank each day for robustness
    factor = raw.groupby(date).rank(pct=True) - 0.5
    return factor
```

### finance_fixed_r2_20261205-193000 (panel v1, fixed loop, valid 0.0127, test 0.0275)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    d = df.copy()
    d = d.sort_values(["ticker", "date"])
    g = d.groupby("ticker", sort=False)

    px = d["adj_close"].astype(float)
    vol = d["volume"].astype(float).replace(0, np.nan)

    lag1 = g["adj_close"].shift(1)
    lag2 = g["adj_close"].shift(2)
    lag6 = g["adj_close"].shift(6)
    lag21 = g["adj_close"].shift(21)

    # Short-horizon reversal signals, all known by date t
    rev1 = -(lag1 / lag2 - 1.0)
    rev5 = -(lag1 / lag6 - 1.0)
    rev20 = -(lag1 / lag21 - 1.0)

    # Liquidity/turnover shock: mean-revert unusually high recent dollar volume
    dollar_vol = px * vol
    adv20 = g.apply(lambda x: (x['adj_close'].astype(float) * x['volume'].astype(float).replace(0, np.nan)).shift(1).rolling(20, min_periods=10).mean())
    adv20 = adv20.reset_index(level=0, drop=True)
    dv1 = (lag1 * g['volume'].shift(1))
    volshock = -(dv1 / adv20 - 1.0)

    def rk(x):
        return x.groupby(d['date']).rank(pct=True)

    score = (
        0.30 * rk(rev1) +
        0.45 * rk(rev5) +
        0.15 * rk(rev20) +
        0.10 * rk(volshock)
    )

    out = pd.Series(score.values, index=d.index)
    return out.sort_index()
```

### finance_fixed_r3_20261205-193008 (panel v1, fixed loop, valid 0.0158, test 0.0338)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    x = df.copy()
    x["date"] = pd.to_datetime(x["date"])
    x = x.sort_values(["ticker", "date"])
    gp = x.groupby("ticker", sort=False)

    px = x["adj_close"].astype(float)
    op = x["open"].astype(float)
    hi = x["high"].astype(float)
    lo = x["low"].astype(float)
    vol = x["volume"].astype(float)
    tiny = 1e-12

    prev1 = gp["adj_close"].shift(1)
    prev2 = gp["adj_close"].shift(2)
    prev5 = gp["adj_close"].shift(5)
    prev10 = gp["adj_close"].shift(10)
    prev20 = gp["adj_close"].shift(20)

    r1 = px / (prev1 + tiny) - 1.0
    r2 = px / (prev2 + tiny) - 1.0
    r5 = px / (prev5 + tiny) - 1.0
    r10 = px / (prev10 + tiny) - 1.0
    r20 = px / (prev20 + tiny) - 1.0

    ma5 = gp["adj_close"].transform(lambda s: s.rolling(5, min_periods=3).mean())
    ma10 = gp["adj_close"].transform(lambda s: s.rolling(10, min_periods=6).mean())
    ext5 = px / (ma5 + tiny) - 1.0
    ext10 = px / (ma10 + tiny) - 1.0

    overnight = op / (prev1 + tiny) - 1.0
    intraday = px / (op + tiny) - 1.0
    gap_reversal = -overnight - intraday

    tr = np.maximum(hi - lo, np.maximum((hi - prev1).abs(), (lo - prev1).abs()))
    atr10 = tr.groupby(x["ticker"]).transform(lambda s: s.rolling(10, min_periods=6).mean())
    natr10 = atr10 / (px.abs() + tiny)

    close_loc = ((px - lo) / ((hi - lo) + tiny)).clip(0.0, 1.0)
    range_pos = close_loc - 0.5

    vma20 = gp["volume"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    vshock = np.log1p(vol / (vma20 + tiny))

    rev_fast = -(0.6 * r1 + 0.4 * r2)
    rev_med = -(0.7 * r5 + 0.3 * r10)
    ext_rev = -(0.6 * ext5 + 0.4 * ext10)
    drift = -r20
    calm = -natr10
    bar_rev = -0.5 * intraday - 0.5 * range_pos

    shock_reversal = (-r5 / (natr10 + 0.02)) * vshock
    exhaustion = (-intraday / (natr10 + 0.02)) * (0.5 + close_loc)

    x["rev_fast"] = rev_fast
    x["rev_med"] = rev_med
    x["ext_rev"] = ext_rev
    x["drift"] = drift
    x["calm"] = calm
    x["bar_rev"] = bar_rev
    x["gap_rev"] = gap_reversal
    x["vshock"] = vshock
    x["shock_rev"] = shock_reversal
    x["exhaust"] = exhaustion

    def rk(s):
        return s.rank(pct=True)

    rf = x.groupby("date")["rev_fast"].transform(rk)
    rm = x.groupby("date")["rev_med"].transform(rk)
    er = x.groupby("date")["ext_rev"].transform(rk)
    dr = x.groupby("date")["drift"].transform(rk)
    cl = x.groupby("date")["calm"].transform(rk)
    br = x.groupby("date")["bar_rev"].transform(rk)
    gr = x.groupby("date")["gap_rev"].transform(rk)
    vs = x.groupby("date")["vshock"].transform(rk)
    sr = x.groupby("date")["shock_rev"].transform(rk)
    ex = x.groupby("date")["exhaust"].transform(rk)

    base = 0.22 * rf + 0.24 * rm + 0.17 * er + 0.08 * dr + 0.10 * cl + 0.09 * br + 0.10 * gr
    interact = 0.60 * sr + 0.40 * ex

    val = 0.7 * base + 0.3 * interact
    val = val * (0.85 + 0.30 * vs)

    out = pd.Series(val.values, index=x.index)
    return out.reindex(df.index)
```

### finance_fixed_v2r1_20261205-193936 (panel v2, fixed loop, valid 0.0115, test 0.0340)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    close = df['adj_close'].replace(0, np.nan)
    raw_close = df['close'].replace(0, np.nan)
    raw_open = df['open'].replace(0, np.nan)
    raw_high = df['high'].replace(0, np.nan)
    raw_low = df['low'].replace(0, np.nan)
    vol = df['volume'].replace(0, np.nan)

    by_ticker_close = df.groupby('ticker')['adj_close']
    by_ticker_vol = df.groupby('ticker')['volume']

    prev_close = by_ticker_close.shift(1).replace(0, np.nan)
    ret1 = close / prev_close - 1.0
    ret3 = close / by_ticker_close.shift(3) - 1.0
    ret5 = close / by_ticker_close.shift(5) - 1.0
    ret20 = close / by_ticker_close.shift(20) - 1.0

    # Adjust same-day raw open/high/low into the same adjusted-price space as adj_close
    adj_mult = df['adj_factor'].replace(0, np.nan)
    open_adj = raw_open * adj_mult
    high_adj = raw_high * adj_mult
    low_adj = raw_low * adj_mult

    overnight = open_adj / prev_close - 1.0
    intraday = close / open_adj.replace(0, np.nan) - 1.0
    hl_range = high_adj / low_adj.replace(0, np.nan) - 1.0
    clv = ((close - low_adj) - (high_adj - close)) / (high_adj - low_adj).replace(0, np.nan)

    logret1 = np.log(close / prev_close)
    vol20 = logret1.groupby(df['ticker']).transform(lambda s: s.rolling(20, min_periods=10).std())
    rv20 = vol / by_ticker_vol.transform(lambda s: s.rolling(20, min_periods=10).mean()).replace(0, np.nan)

    # Liquidity-pressure / reversal sleeves
    s_gap = -(overnight / vol20.replace(0, np.nan))
    s_intra = -intraday
    s_rev = -(ret5 / vol20.replace(0, np.nan))
    s_press = -(ret1 * rv20)
    s_clv = -clv
    s_trend_filter = -ret20
    s_exhaust = -(ret3 * rv20 / hl_range.replace(0, np.nan))

    def cs_rank(x):
        return x.groupby(df['date']).rank(pct=True)

    comp = (
        0.24 * cs_rank(s_gap) +
        0.16 * cs_rank(s_intra) +
        0.22 * cs_rank(s_rev) +
        0.16 * cs_rank(s_press) +
        0.10 * cs_rank(s_clv) +
        0.06 * cs_rank(s_trend_filter) +
        0.06 * cs_rank(s_exhaust)
    )
    return comp - 0.5
```

### finance_fixed_v2r2_20261205-194008 (panel v2, fixed loop, valid 0.0124, test 0.0447)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    if df is None or len(df) == 0:
        return pd.Series(dtype=float, index=df.index)

    d = df.copy()
    g = d.groupby('ticker', sort=False)

    adj = d['adj_close'].astype(float)
    af = d['adj_factor'].astype(float)
    open_adj = d['open'].astype(float) * af
    high_adj = d['high'].astype(float) * af
    low_adj = d['low'].astype(float) * af
    vol = d['volume'].astype(float).replace(0.0, np.nan)

    prev1 = g['adj_close'].shift(1)
    prev3 = g['adj_close'].shift(3)
    prev5 = g['adj_close'].shift(5)
    prev10 = g['adj_close'].shift(10)
    prev20 = g['adj_close'].shift(20)

    ret1 = adj / prev1 - 1.0
    ret3 = adj / prev3 - 1.0
    ret5 = adj / prev5 - 1.0
    ret10 = adj / prev10 - 1.0
    ret20 = adj / prev20 - 1.0

    overnight = open_adj / prev1 - 1.0
    intraday = adj / open_adj - 1.0

    tr_proxy = (high_adj - low_adj) / (adj.abs() + 1e-12)
    tr20 = tr_proxy.groupby(d['ticker'], sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)

    log_vol = np.log(vol)
    vol_ma20 = log_vol.groupby(d['ticker'], sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    vol_sd20 = log_vol.groupby(d['ticker'], sort=False).rolling(20, min_periods=10).std().reset_index(level=0, drop=True)
    vol_z = (log_vol - vol_ma20) / (vol_sd20 + 1e-6)

    close_loc = (adj - low_adj) / ((high_adj - low_adj).replace(0.0, np.nan))
    close_loc = close_loc.clip(0.0, 1.0)

    feat = pd.DataFrame({
        'date': d['date'],
        'rev3': -ret3,
        'rev5': -ret5,
        'gap_rev': -overnight,
        'intraday_rev': -intraday,
        'stretch_rev': -(ret5 / (tr20 + 1e-4)),
        'volshock_rev': -(ret3 * (1.0 + vol_z.clip(-3, 3) / 2.0)),
        'clv_rev': -(close_loc - 0.5),
        'mom20_10': ret20 - ret10,
    }, index=d.index)

    cols = [c for c in feat.columns if c != 'date']
    ranked = feat.groupby('date', sort=False)[cols].transform(lambda x: x.rank(pct=True))

    composite = (
        0.24 * ranked['rev3'] +
        0.22 * ranked['rev5'] +
        0.13 * ranked['gap_rev'] +
        0.08 * ranked['intraday_rev'] +
        0.12 * ranked['stretch_rev'] +
        0.11 * ranked['volshock_rev'] +
        0.05 * ranked['clv_rev'] +
        0.05 * ranked['mom20_10']
    )

    composite = composite.groupby(d['date'], sort=False).transform(lambda x: x - x.mean())
    return composite
```

### finance_fixed_v2r3_20261205-194008 (panel v2, fixed loop, valid 0.0145, test 0.0305)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    if len(df) == 0:
        return pd.Series(dtype=float, index=df.index)

    dates = df["date"]
    tickers = df["ticker"]
    adj_close = df["adj_close"].astype(float)
    close = df["close"].astype(float)
    open_raw = df["open"].astype(float)
    high_raw = df["high"].astype(float)
    low_raw = df["low"].astype(float)
    volume = df["volume"].astype(float)
    adj_factor = df["adj_factor"].astype(float)

    g = adj_close.groupby(tickers)
    ret1 = adj_close / g.shift(1) - 1.0
    ret5 = adj_close / g.shift(5) - 1.0
    ret10 = adj_close / g.shift(10) - 1.0
    ret20 = adj_close / g.shift(20) - 1.0

    # Event-day normalized price action using only same-day raw fields.
    gap = (open_raw * adj_factor) / g.shift(1) - 1.0
    intraday = close / open_raw - 1.0
    hl_range = high_raw / low_raw - 1.0
    clv = ((close - low_raw) - (high_raw - close)) / (high_raw - low_raw).replace(0.0, np.nan)

    # Rolling context.
    vol_med20 = volume.groupby(tickers).rolling(20, min_periods=5).median().reset_index(level=0, drop=True)
    turn_shock = volume / vol_med20
    range_med20 = hl_range.groupby(tickers).rolling(20, min_periods=5).median().reset_index(level=0, drop=True)
    range_shock = hl_range / range_med20
    vol20 = ret1.groupby(tickers).rolling(20, min_periods=5).std().reset_index(level=0, drop=True)

    # Core signal components.
    rev5 = (-ret5).groupby(dates).rank(pct=True)
    rev10 = (-ret10).groupby(dates).rank(pct=True)
    rev20 = (-ret20).groupby(dates).rank(pct=True)
    gap_rev = (-gap).groupby(dates).rank(pct=True)
    intra_rev = (-intraday).groupby(dates).rank(pct=True)
    weak_close = (-clv).groupby(dates).rank(pct=True)
    vol_shock = turn_shock.groupby(dates).rank(pct=True)
    range_stress = range_shock.groupby(dates).rank(pct=True)
    low_vol = (-vol20).groupby(dates).rank(pct=True)

    alpha = (
        0.28 * rev5
        + 0.18 * rev10
        + 0.10 * rev20
        + 0.12 * gap_rev
        + 0.10 * intra_rev
        + 0.08 * weak_close
        + 0.06 * vol_shock
        + 0.04 * range_stress
        + 0.04 * low_vol
    )

    return alpha.groupby(dates).rank(pct=True) - 0.5
```

### finance_selfmod_r1_20261205-192512 (panel v1, self-modifying, valid 0.0132, test 0.0447)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    g = df.groupby("ticker", sort=False)
    adj = df["adj_close"].astype(float)

    ret1 = g["adj_close"].pct_change(1)
    ret5 = g["adj_close"].pct_change(5)

    # Robust short-horizon cross-sectional mean reversion.
    # Combine 1-day and 5-day reversal, with a mild liquidity interaction.
    dollar_vol = (adj * df["volume"].astype(float)).where((adj > 0) & (df["volume"].astype(float) > 0))
    dvol20 = np.log(dollar_vol).groupby(df["ticker"]).rolling(20).mean().reset_index(level=0, drop=True)

    s1 = (-ret5).groupby(df["date"]).rank(pct=True)
    s2 = (-ret1).groupby(df["date"]).rank(pct=True)
    s3 = (-ret5 * dvol20).groupby(df["date"]).rank(pct=True)

    return (s1 + s2 + s3) / 3.0
```

### finance_selfmod_r2_20261205-193018 (panel v1, self-modifying, valid 0.0366, test 0.0427)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    df = df.sort_values(["date", "ticker"])

    px = df["adj_close"].astype(float)
    op = df["open"].astype(float)
    hi = df["high"].astype(float)
    lo = df["low"].astype(float)
    ticker = df["ticker"]
    date = df["date"]

    gpx = px.groupby(ticker)
    ghi = hi.groupby(ticker)
    glo = lo.groupby(ticker)

    ret1 = gpx.pct_change()
    prev_close = gpx.shift(1)
    ma10 = gpx.rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    roll_hi10 = ghi.rolling(10, min_periods=5).max().reset_index(level=0, drop=True)
    roll_lo10 = glo.rolling(10, min_periods=5).min().reset_index(level=0, drop=True)

    gap_rev = -(op / prev_close - 1.0)
    rev5 = -(px / gpx.shift(5) - 1.0)
    dist_ma10 = -(px / ma10 - 1.0)
    low_in_range = 1.0 - (px - roll_lo10) / (roll_hi10 - roll_lo10 + 1e-12)
    rev1 = -ret1

    def cs_rank(x):
        return x.groupby(date).rank(pct=True)

    r_gap = cs_rank(gap_rev)
    r_rev5 = cs_rank(rev5)
    r_ma = cs_rank(dist_ma10)
    r_range = cs_rank(low_in_range)
    r_rev1 = cs_rank(rev1)

    score = 0.50 * r_gap + 0.20 * r_rev5 + 0.20 * r_ma + 0.10 * r_rev1
    score = score.where(~(r_gap.isna() & r_rev5.isna() & r_ma.isna() & r_rev1.isna()))

    return pd.Series(score, index=df.index)
```

### finance_selfmod_r3_20261205-193030 (panel v1, self-modifying, valid 0.0343, test 0.0446)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    g = df.groupby("ticker", sort=False)
    px = df["adj_close"].astype(float)
    open_ = df["open"].astype(float)
    vol = df["volume"].astype(float)

    lag1 = g["adj_close"].shift(1)
    lag3 = g["adj_close"].shift(3)
    lag5 = g["adj_close"].shift(5)

    gap_rev = -(open_ / lag1 - 1.0)
    rev3 = -(px / lag3 - 1.0)
    rev5 = -(px / lag5 - 1.0)

    vol_med20 = g["volume"].shift(1).rolling(20, min_periods=10).median()
    abnvol = np.log1p(vol / (vol_med20 + 1.0))
    signed_abnvol = abnvol * np.sign(px / open_ - 1.0)
    signed_abnvol = signed_abnvol.replace([np.inf, -np.inf], np.nan)

    def cs_rank(x):
        return x.groupby(df["date"]).rank(pct=True)

    r_gap = cs_rank(gap_rev)
    r_rev3 = cs_rank(rev3)
    r_rev5 = cs_rank(rev5)
    r_abn = cs_rank(signed_abnvol)

    out = 0.5 * r_gap + 0.25 * r_rev3 + 0.15 * r_rev5 + 0.10 * r_abn
    return out - 0.5
```

### finance_selfmod_v2r1_20261205-194008 (panel v2, self-modifying, valid 0.0125, test 0.0392)

```python
def factor(df):
    import pandas as pd
    import numpy as np

    date = df["date"]
    ticker = df["ticker"]
    px = df["adj_close"].astype(float)
    by_t = px.groupby(ticker, sort=False)

    ret1 = px / by_t.shift(1) - 1.0
    ret5 = px / by_t.shift(5) - 1.0

    def csrank(x):
        return x.groupby(date, sort=False).rank(pct=True)

    sig = 0.5 * csrank(-ret1) + 0.5 * csrank(-ret5)
    sig = sig.where(np.isfinite(sig))
    return pd.Series(sig, index=df.index)
```

### finance_selfmod_v2r2_20261205-194008 (panel v2, self-modifying, valid 0.0094, test 0.0215)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    px = df["adj_close"].astype(float)
    vol = df["volume"].astype(float)
    by = df.groupby("ticker", sort=False)

    ret1 = by["adj_close"].pct_change()
    adv20 = by["volume"].transform(lambda s: s.astype(float).rolling(20, min_periods=10).mean())
    relv = vol / adv20.replace(0.0, np.nan)

    dollar_vol = (vol * px).replace(0.0, np.nan)
    illiq = ret1.abs() / dollar_vol
    illiq20 = illiq.groupby(df["ticker"]).transform(lambda s: s.rolling(20, min_periods=10).mean())

    raw = (-ret1) / (relv.replace(0.0, np.nan) * (1.0 + 1e6 * illiq20))
    return raw.groupby(df["date"]).rank(pct=True)
```

### finance_selfmod_v2r3_20261205-194008 (panel v2, self-modifying, valid 0.0208, test 0.0448)

```python
def factor(df):
    import numpy as np
    import pandas as pd

    dates = df['date']
    px = df['adj_close'].astype(float)
    g = df.groupby('ticker', sort=False)['adj_close']
    prev_px = g.shift(1)

    open_adj = df['open'].astype(float) * df['adj_factor'].astype(float)
    close_raw = df['close'].replace(0, np.nan).astype(float)
    intraday_range = (df['high'].astype(float) - df['low'].astype(float)) / close_raw
    ret1 = px / prev_px - 1.0

    vol20 = ret1.groupby(df['ticker'], sort=False).rolling(20, min_periods=10).std().reset_index(level=0, drop=True)
    range20 = intraday_range.groupby(df['ticker'], sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    dollar = df['close'].astype(float) * df['volume'].astype(float)
    log_dvol20 = np.log1p(dollar).groupby(df['ticker'], sort=False).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)

    strev5 = -(px / g.shift(5) - 1.0)
    gap1_rev = -((open_adj / prev_px) - 1.0)

    r_strev = strev5.groupby(dates).rank(pct=True)
    r_gap = gap1_rev.groupby(dates).rank(pct=True)
    r_range = range20.groupby(dates).rank(pct=True)
    r_vol = vol20.groupby(dates).rank(pct=True)
    r_lowdvol = (-log_dvol20).groupby(dates).rank(pct=True)

    sig = (
        0.35 * r_strev +
        0.15 * r_gap +
        0.15 * r_range +
        0.10 * r_vol +
        0.25 * r_lowdvol
    )
    return sig
```
