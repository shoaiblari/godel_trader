"""Fixed universe of liquid US large-cap stocks with (mostly) continuous daily
history since 2010 on Yahoo Finance.

The list is deliberately static: it was written down by hand before any
experiment ran, and tickers with insufficient coverage are dropped by
``download_data.py`` at download time.  Survivorship bias is acknowledged in
the report: these are companies that still exist in late 2026.
"""

UNIVERSE = sorted(set("""
AAPL MSFT AMZN GOOGL NVDA JPM JNJ V PG UNH HD MA XOM CVX BAC PFE KO PEP MRK WMT
DIS CSCO INTC CMCSA VZ T ABT ORCL ACN NKE MCD COST TMO AMGN TXN HON LLY DHR NEE
UNP LOW QCOM UPS BMY SBUX RTX GS MS BLK CAT IBM AXP MDT GE DE MMM GILD ADP INTU
ISRG BKNG AMD TJX MO CVS CI SCHW PNC USB C WFC SPGI ADBE CRM NFLX AMAT MU LRCX
ADI KLAC REGN VRTX BIIB CL KMB GD LMT NOC BA EMR ETN ITW APD ECL SHW FDX CSX NSC
WM MAR EBAY COP SLB EOG OXY DUK SO D AEP EXC SRE PLD AMT SPG O AIG MET PRU TRV
ALL CB BK STT TROW COF DFS AON MMC BRK-B F HPQ TGT DG ROST YUM CMG EL AZO ORLY
""".split()))
