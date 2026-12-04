"""Are the post-quantum candidates cheap or dear, and is the news already in the price? The plan's own measures, at one close.

For each name: the price-to-sales rank within its own two years (the plan buys nothing at 95 or above, half at 80 or above),
how far the close is above the +1 sigma band of 20 days and the 5-day move (the plan buys nothing above the band or after
+15% in 5 days), the 50-day z-score, and the quality test for names outside the core (sales of the last four quarters up
8% or more on the year before, and an operating profit). Prices and statements come straight from the API, so the plan's
caches are not touched. The table is also written to cache/pqc_value.csv.

Usage: python draft/pqc_value.py [2026-12-03]
"""
import os
import sys

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from indicator_compare import as_of, trailing_rank

HERE = os.path.dirname(os.path.abspath(__file__))
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-03"
NAMES = "PANW LSCC FFIV FTNT QLYS TENB NET ATEN AKAM RMBS NXPI STM MCHP IBM CHKP RDWR LAES ARQQ QUBT GDDY VRSN GEN".split()
data = DataClient(make_client())
close = {}
for i in range(0, len(NAMES), 5):
    resp = data.market_data.get_batch_history_bar(NAMES[i:i + 5], "US_STOCK", "D", count="1200").json()
    for item in resp["result"]:
        b = pd.DataFrame(item.get("result") or [])
        if len(b):
            day = pd.to_datetime(b.time, utc=True).dt.tz_convert("America/New_York").dt.normalize().dt.tz_localize(None)
            close[item["symbol"]] = pd.Series(b.close.astype(float).values, index=day).sort_index()[:DAY]
rows = []
for s in NAMES:
    c = close.get(s)
    if c is None:
        rows.append(dict(name=s, note="no prices")); continue
    row = dict(name=s, last=c.index[-1].date(), close=c.iloc[-1], d5=(c.iloc[-1] / c.iloc[-6] - 1) * 100, d20=(c.iloc[-1] / c.iloc[-21] - 1) * 100,
               off_high=(c.iloc[-1] / c.iloc[-300:].max() - 1) * 100)
    band = c.rolling(20).mean() + c.rolling(20).std()
    row["over_band"] = (c.iloc[-1] / band.iloc[-1] - 1) * 100
    logp = np.log(c)
    row["z50"] = ((logp - logp.rolling(50).mean()) / logp.rolling(50).std()).iloc[-1]
    try:
        inc = pd.DataFrame(data.fundamentals.get_financials_income(s, type="QUARTERLY", count=20).json())
        inc = inc.assign(pub=pd.to_datetime(inc.publish_date), end=pd.to_datetime(inc.end_date)).sort_values("end")
        inc = inc[inc.pub.notna()]
        rev, shares, op = pd.to_numeric(inc.total_revenue, errors="coerce"), pd.to_numeric(inc.diluted_avg_shares, errors="coerce"), pd.to_numeric(inc.op_income, errors="coerce")
        sps = pd.Series((rev / shares).rolling(4).sum().values, index=inc.pub.values).dropna().groupby(level=0).last().sort_index()
        ps = (c / as_of(sps, c.index)).dropna()
        rank = trailing_rank(ps) * 100
        row.update(ps=ps.iloc[-1], ps_mid=ps.iloc[-500:].median(), rank=rank.iloc[-1], quarters=len(inc), last_pub=inc.pub.max().date())
        r4, o4 = rev.rolling(4).sum(), op.rolling(4).sum()
        row.update(growth=(r4.iloc[-1] / r4.iloc[-5] - 1) * 100 if len(r4) >= 5 else np.nan, margin=o4.iloc[-1] / r4.iloc[-1] * 100)
        row["quality"] = "ok" if (row["growth"] >= 8 and o4.iloc[-1] > 0) else "no"
    except Exception as e:
        row["note"] = "no statements: " + str(e)[:60]
    rows.append(row)
t = pd.DataFrame(rows).set_index("name")
pd.set_option("display.width", 250, "display.float_format", "{:.1f}".format)
print("as of the close of", DAY)
print(t.to_string())
t.to_csv(os.path.join(HERE, "cache", "pqc_value.csv"))
