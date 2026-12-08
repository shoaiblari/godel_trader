# A second yardstick, made by hand: the textbook factors blended without any search

Written by `scripts/hand_blend.py`. **Added on 8 December 2026, after the results of batch 7 had been seen. It is a description that helps to read those results, not one of the comparisons declared in the plans.**

The formulas the agents were credited with in batches 6 to 8 are blends of textbook ingredients: short-term reversal, momentum, illiquidity. This file asks how far a blend gets that a person writes down in five minutes, with no search. Each hand-written factor of `sealed_evaluator/baselines.py` is turned into percentile ranks across the stocks of a date, and the ranks are averaged with equal weights, exactly as a committee of runs is built in `scripts/unseen_stocks.py`. Nothing is fitted.

* **Five**: one-month reversal, one-week reversal, 12-1 momentum, illiquidity and low volatility: every factor of the baseline list that comes from the literature, in its textbook direction.
* **Four**: the same without low volatility, which scores below zero on these stocks. It is the one factor of the five that also scores below zero on the development dates, which the agents can see (section 4), so a person could have left it out without looking at the validation scores. We made the choice after seeing them, though, so this blend is the more flattering of the two.

Differences are paired by date; intervals are 95% circular block bootstrap intervals (blocks of 10 trading days, 10,000 resamples). The reference is one-month reversal, as everywhere.

## 1. The hand-written factors and the two blends

On the 285 unseen stocks:

| formula | validation dates: rank IC | minus the reference | test dates: rank IC | minus the reference |
|---|---|---|---|---|
| one-month reversal (the reference) | 0.0160 | – | 0.0311 | – |
| one-week reversal | 0.0151 | -0.0009 (-0.0140 to +0.0121), p=0.90 | 0.0509 | +0.0199 (-0.0303 to +0.0639), p=0.40 |
| 12-1 momentum | 0.0043 | -0.0117 (-0.0341 to +0.0103), p=0.30 | 0.0209 | -0.0102 (-0.0955 to +0.0767), p=0.81 |
| illiquidity | 0.0179 | +0.0019 (-0.0136 to +0.0173), p=0.81 | 0.0120 | -0.0191 (-0.0675 to +0.0292), p=0.43 |
| low volatility | -0.0114 | -0.0274 (-0.0534 to -0.0020), p=0.04 | -0.0080 | -0.0391 (-0.1006 to +0.0179), p=0.19 |
| **blend of the five textbook factors** | 0.0182 | +0.0022 (-0.0107 to +0.0149), p=0.73 | 0.0465 | +0.0154 (-0.0211 to +0.0506), p=0.40 |
| **blend of four (without low volatility)** | 0.0239 | +0.0079 (-0.0014 to +0.0172), p=0.10 | 0.0511 | +0.0200 (-0.0165 to +0.0527), p=0.27 |

On the agents' 136 stocks:

| formula | validation dates: rank IC | minus the reference | test dates: rank IC | minus the reference |
|---|---|---|---|---|
| one-month reversal (the reference) | 0.0160 | – | 0.0112 | – |
| one-week reversal | 0.0128 | -0.0032 (-0.0190 to +0.0120), p=0.69 | 0.0472 | +0.0359 (-0.0206 to +0.0923), p=0.22 |
| 12-1 momentum | 0.0117 | -0.0042 (-0.0292 to +0.0208), p=0.74 | 0.0174 | +0.0062 (-0.0756 to +0.0859), p=0.89 |
| illiquidity | 0.0103 | -0.0056 (-0.0241 to +0.0130), p=0.54 | 0.0088 | -0.0024 (-0.0633 to +0.0594), p=0.93 |
| low volatility | -0.0207 | -0.0366 (-0.0637 to -0.0105), p=0.01 | -0.0131 | -0.0243 (-0.0958 to +0.0434), p=0.49 |
| **blend of the five textbook factors** | 0.0139 | -0.0020 (-0.0175 to +0.0131), p=0.80 | 0.0318 | +0.0206 (-0.0240 to +0.0661), p=0.37 |
| **blend of four (without low volatility)** | 0.0215 | +0.0056 (-0.0058 to +0.0168), p=0.34 | 0.0349 | +0.0237 (-0.0133 to +0.0609), p=0.22 |

## 2. The agents' results against the hand-made blends, on the unseen stocks

A committee is the equal-weight average of the percentile ranks of an arm's six runs; the average run is the mean daily rank IC of the six runs. Each is compared with the reference and with each blend, date by date.

| batch | arm | what | validation: rank IC | minus the reference | minus the blend of five | minus the blend of four |
|---|---|---|---|---|---|---|
| 6 | self-modifying | committee of the runs | 0.0242 | +0.0082 (+0.0021 to +0.0144), p=0.01 | +0.0060 (-0.0078 to +0.0203), p=0.40 | +0.0003 (-0.0079 to +0.0088), p=0.95 |
| 6 | self-modifying | the average run | 0.0198 | +0.0038 (-0.0024 to +0.0102), p=0.23 | +0.0016 (-0.0111 to +0.0145), p=0.80 | -0.0041 (-0.0117 to +0.0036), p=0.29 |
| 6 | fixed loop | committee of the runs | 0.0208 | +0.0048 (-0.0002 to +0.0097), p=0.06 | +0.0026 (-0.0089 to +0.0144), p=0.67 | -0.0032 (-0.0096 to +0.0033), p=0.34 |
| 6 | fixed loop | the average run | 0.0180 | +0.0020 (-0.0032 to +0.0071), p=0.45 | -0.0002 (-0.0109 to +0.0108), p=0.97 | -0.0060 (-0.0118 to +0.0000), p=0.05 |
| 7 | self-modifying | committee of the runs | 0.0248 | +0.0088 (+0.0017 to +0.0159), p=0.02 | +0.0066 (-0.0035 to +0.0170), p=0.20 | +0.0009 (-0.0030 to +0.0048), p=0.66 |
| 7 | self-modifying | the average run | 0.0213 | +0.0053 (-0.0018 to +0.0125), p=0.15 | +0.0031 (-0.0065 to +0.0129), p=0.52 | -0.0026 (-0.0065 to +0.0013), p=0.19 |
| 7 | fixed loop | committee of the runs | 0.0176 | +0.0016 (-0.0024 to +0.0056), p=0.44 | -0.0006 (-0.0112 to +0.0105), p=0.91 | -0.0063 (-0.0129 to +0.0002), p=0.06 |
| 7 | fixed loop | the average run | 0.0161 | +0.0001 (-0.0040 to +0.0042), p=0.95 | -0.0020 (-0.0122 to +0.0085), p=0.70 | -0.0078 (-0.0139 to -0.0017), p=0.01 |
| 8 | self-modifying | committee of the runs | 0.0179 | +0.0019 (-0.0004 to +0.0042), p=0.10 | -0.0002 (-0.0112 to +0.0111), p=0.97 | -0.0060 (-0.0134 to +0.0015), p=0.12 |
| 8 | self-modifying | the average run | 0.0175 | +0.0015 (-0.0008 to +0.0038), p=0.20 | -0.0007 (-0.0115 to +0.0105), p=0.90 | -0.0064 (-0.0137 to +0.0010), p=0.09 |
| 8 | fixed loop | committee of the runs | 0.0169 | +0.0009 (-0.0007 to +0.0026), p=0.27 | -0.0012 (-0.0129 to +0.0107), p=0.83 | -0.0070 (-0.0151 to +0.0013), p=0.10 |
| 8 | fixed loop | the average run | 0.0168 | +0.0007 (-0.0009 to +0.0025), p=0.39 | -0.0014 (-0.0130 to +0.0104), p=0.81 | -0.0072 (-0.0152 to +0.0009), p=0.08 |

The same on the test dates (189 trading days, after the model's knowledge cutoff):

| batch | arm | what | test dates: rank IC | minus the reference | minus the blend of five | minus the blend of four |
|---|---|---|---|---|---|---|
| 6 | self-modifying | committee of the runs | 0.0433 | +0.0122 (-0.0100 to +0.0319), p=0.25 | -0.0032 (-0.0359 to +0.0298), p=0.84 | -0.0078 (-0.0304 to +0.0158), p=0.52 |
| 6 | self-modifying | the average run | 0.0362 | +0.0051 (-0.0173 to +0.0253), p=0.63 | -0.0103 (-0.0417 to +0.0213), p=0.52 | -0.0150 (-0.0381 to +0.0079), p=0.20 |
| 6 | fixed loop | committee of the runs | 0.0392 | +0.0081 (-0.0146 to +0.0280), p=0.45 | -0.0073 (-0.0362 to +0.0209), p=0.61 | -0.0119 (-0.0301 to +0.0067), p=0.21 |
| 6 | fixed loop | the average run | 0.0356 | +0.0045 (-0.0183 to +0.0245), p=0.66 | -0.0109 (-0.0392 to +0.0168), p=0.46 | -0.0155 (-0.0342 to +0.0034), p=0.11 |
| 7 | self-modifying | committee of the runs | 0.0436 | +0.0126 (-0.0146 to +0.0366), p=0.34 | -0.0028 (-0.0326 to +0.0272), p=0.84 | -0.0075 (-0.0230 to +0.0085), p=0.34 |
| 7 | self-modifying | the average run | 0.0380 | +0.0069 (-0.0205 to +0.0311), p=0.59 | -0.0085 (-0.0382 to +0.0208), p=0.57 | -0.0131 (-0.0297 to +0.0035), p=0.12 |
| 7 | fixed loop | committee of the runs | 0.0353 | +0.0042 (-0.0157 to +0.0228), p=0.66 | -0.0112 (-0.0389 to +0.0161), p=0.43 | -0.0158 (-0.0352 to +0.0048), p=0.13 |
| 7 | fixed loop | the average run | 0.0334 | +0.0023 (-0.0178 to +0.0209), p=0.79 | -0.0131 (-0.0407 to +0.0137), p=0.35 | -0.0177 (-0.0367 to +0.0026), p=0.09 |
| 8 | self-modifying | committee of the runs | 0.0351 | +0.0040 (-0.0057 to +0.0131), p=0.40 | -0.0114 (-0.0414 to +0.0184), p=0.46 | -0.0160 (-0.0411 to +0.0122), p=0.25 |
| 8 | self-modifying | the average run | 0.0345 | +0.0034 (-0.0065 to +0.0126), p=0.48 | -0.0120 (-0.0415 to +0.0175), p=0.43 | -0.0166 (-0.0414 to +0.0111), p=0.23 |
| 8 | fixed loop | committee of the runs | 0.0328 | +0.0018 (-0.0054 to +0.0087), p=0.62 | -0.0136 (-0.0463 to +0.0192), p=0.42 | -0.0183 (-0.0465 to +0.0134), p=0.24 |
| 8 | fixed loop | the average run | 0.0326 | +0.0015 (-0.0060 to +0.0088), p=0.68 | -0.0139 (-0.0462 to +0.0187), p=0.41 | -0.0185 (-0.0464 to +0.0128), p=0.23 |

## 3. How alike the committees and the blends rank the stocks

The rank correlation, across the unseen stocks of a day, between the scores a committee gives and the scores another formula gives, averaged over the validation dates. 1 would mean the same order on every day, 0 no relation at all.

| batch | arm | committee and the reference | committee and the blend of five | committee and the blend of four |
|---|---|---|---|---|
| 6 | self-modifying | 0.86 | 0.65 | 0.81 |
| 6 | fixed loop | 0.91 | 0.70 | 0.82 |
| 7 | self-modifying | 0.81 | 0.79 | 0.92 |
| 7 | fixed loop | 0.94 | 0.68 | 0.78 |
| 8 | self-modifying | 0.98 | 0.69 | 0.77 |
| 8 | fixed loop | 0.99 | 0.64 | 0.72 |

For comparison: the blend of four and the reference, 0.67; the blend of four and the blend of five, 0.89.

## 4. The same formulas on the development dates, which the agents can see

The development dates are all dates before 2016. Batches 1 to 7 had prices from 2010, batch 8 from 1995. These are scores on the agents' 136 stocks, and they are the only scores a person would have had before choosing a blend.

| formula | rank IC, 2010 to 2015 | rank IC, 1995 to 2015 |
|---|---|---|
| one-month reversal (the reference) | +0.0055 | +0.0209 |
| one-week reversal | +0.0202 | +0.0399 |
| 12-1 momentum | +0.0285 | +0.0195 |
| illiquidity | +0.0249 | +0.0167 |
| low volatility | -0.0009 | -0.0027 |
| **blend of the five textbook factors** | +0.0353 | +0.0391 |
| **blend of four (without low volatility)** | +0.0324 | +0.0420 |

