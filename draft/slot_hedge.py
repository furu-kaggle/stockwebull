"""Which slot is a real way out of the security names? Three views of each candidate, from daily closes (read only).

  link     correlation of weekly returns with the security basket (the plan's 22 names, equal weight) over two years
  bad      its average return on the days the basket fell 2% or more, and on the days the three big clouds
           (AMZN, MSFT, GOOGL, equal weight) fell 2.5% or more: the nearest thing in the data to "the clouds are hit"
  falls    its return through each of the basket's four deepest falls since 2022 (peak to trough)
and where it stands now: PER, PSR, the PSR's rank in its own two years, the move since 2026-12-01 and from its high.

Writes cache/slot_hedge.csv and prints the table.
Usage: python draft/slot_hedge.py
"""
import os

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from diversify_stress import episodes
from pqc_etf_value import NAMES, bars, one_name

HERE = os.path.dirname(os.path.abspath(__file__))
GROUPS = {
    "defense: makers": ["NOC", "LMT", "GD", "LHX", "RTX"],
    "defense: government IT and cyber work": ["BAH", "LDOS", "SAIC", "CACI"],
    "quantum": ["IONQ", "RGTI", "QBTS", "QNT", "INFQ"],
    "post-quantum parts": ["RMBS", "STM", "LSCC"],
    "staples": ["MCD", "PEP"],
    "clouds": ["AMZN", "MSFT", "GOOGL"],
    "market": ["SPY", "QQQ"],
}
CLOUDS = GROUPS["clouds"]


def main():
    data = DataClient(make_client())
    others = [s for g in GROUPS.values() for s in g]
    close = pd.DataFrame(bars(data, NAMES + others)).sort_index()
    ret = close.pct_change()
    basket, cloud = ret[NAMES].mean(axis=1), ret[CLOUDS].mean(axis=1)
    index = (1 + basket.fillna(0)).cumprod()
    falls = episodes(index["2022-03-01":], n=4)
    weekly = close.resample("W-FRI").last().pct_change()
    wk_basket = weekly[NAMES].mean(axis=1)
    bad, cloud_bad = basket[basket <= -0.02].index, cloud[cloud <= -0.025].index
    print(f"sessions {close.index[0].date()} to {close.index[-1].date()}; basket bad days {len(bad)}, cloud bad days {len(cloud_bad)}")
    print("falls of the basket:", [(str(a.date()), str(b.date()), round(d, 1)) for a, b, d in falls])
    print(f"basket on cloud bad days {basket[cloud_bad].mean() * 100:+.2f}%, clouds on basket bad days {cloud[bad].mean() * 100:+.2f}%")

    rows = []
    for group, names in GROUPS.items():
        for s in names:
            c, r = close[s].dropna(), ret[s]
            row = dict(group=group, symbol=s, since=str(c.index[0].date()),
                       link=weekly[s].iloc[-104:].corr(wk_basket.iloc[-104:]),
                       bad=r[bad].mean() * 100, bad_up=(r[bad].dropna() > 0).mean() * 100, bad_n=int(r[bad].notna().sum()),
                       cloud_bad=r[cloud_bad].mean() * 100, cloud_bad_up=(r[cloud_bad].dropna() > 0).mean() * 100,
                       vol=r.iloc[-250:].std() * np.sqrt(250) * 100, year=(c.iloc[-1] / c.iloc[-251] - 1) * 100 if len(c) > 251 else np.nan,
                       dec=(c.iloc[-1] / c[:"2026-12-01"].iloc[-1] - 1) * 100, off_high=(c.iloc[-1] / c.iloc[-250:].max() - 1) * 100)
            for i, (a, b, _) in enumerate(falls, 1):
                row[f"fall{i}"] = (c[:b].iloc[-1] / c[:a].iloc[-1] - 1) * 100 if len(c[:a]) else np.nan
            if group not in ("market",):
                try:
                    f = one_name(data, s, c)
                    row.update(per=f["cap_after"] / f["net"] if f["net"] > 0 else np.nan, psr=f["ps"], rank=f["rank_after"], growth=f["growth"])
                except Exception as e:
                    row["note"] = str(e)[:50]
            rows.append(row)
    t = pd.DataFrame(rows).set_index("symbol")
    t.to_csv(os.path.join(HERE, "cache", "slot_hedge.csv"))
    pd.set_option("display.width", 250)
    cols = ["link", "bad", "bad_up", "cloud_bad", "cloud_bad_up", "fall1", "fall2", "fall3", "fall4", "vol", "year", "dec", "off_high", "per", "psr", "rank", "growth"]
    for group in GROUPS:
        print("\n" + group)
        print(t[t.group == group][[c for c in cols if c in t]].round(1).to_string())
    g = t.groupby("group")[["link", "bad", "cloud_bad", "fall1", "fall2", "fall3", "fall4", "vol"]].median().round(1)
    print("\nmedians by group\n" + g.to_string())


if __name__ == "__main__":
    main()
