"""After a security stock falls hard on its results, was that a time to buy?

Events: the day a stock reacted to quarterly results (the larger move of the publish date and the next trading
day), for the plan's 22 security names, as far back as the income statements go (about five years).
For each event, from the close of the reaction day:
  how the stock did over the next 5, 20 and 60 trading days, in itself and against the average of the 22 names
  the lowest close in the next 10 and 20 days (what a limit order below the reaction-day close would have caught)
Then, for one stock (default OKTA): where its valuation stands at a given price, on the yardstick the plan uses
(rank of price-to-sales within its own last 500 trading days), and the prices at which the rank would be 80/50/20.

Usage: python draft/earnings_dip.py [SYMBOL] [PRICE]
"""
import sys

import numpy as np
import pandas as pd

from data import load_bars, load_income
from indicator_compare import as_of, load_per_share
from long_history import prices
from universe import UNIVERSE

SYMBOLS = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
AHEAD = (5, 20, 60)


def events(adj):
    ret = adj.pct_change()
    group = ret.mean(axis=1)                                  # the 22 names, equal weight
    income = load_income(SYMBOLS)
    rows = []
    for s in SYMBOLS:
        if s not in adj:
            continue
        a = adj[s].dropna()
        for pub in pd.to_datetime(income[(income.symbol == s) & income.publish_date.notna()].publish_date.unique()):
            pos = a.index.searchsorted(pub)
            if pos < 60 or pos + 1 >= len(a):
                continue
            day = max((pos, pos + 1), key=lambda p: abs(a.iloc[p] / a.iloc[p - 1] - 1))      # results come before the open or after the close
            row = dict(symbol=s, day=a.index[day], move=(a.iloc[day] / a.iloc[day - 1] - 1) * 100, run_up=(a.iloc[day - 1] / a.iloc[day - 61] - 1) * 100 if day >= 61 else np.nan)
            for n in AHEAD:
                if day + n < len(a):
                    own = a.iloc[day + n] / a.iloc[day] - 1
                    base = (1 + group.loc[a.index[day + 1]:a.index[day + n]]).prod() - 1
                    row[f"next{n}"], row[f"rel{n}"] = own * 100, (own - base) * 100
            for n in (10, 20):
                if day + n < len(a):
                    row[f"low{n}"] = (a.iloc[day + 1:day + n + 1].min() / a.iloc[day] - 1) * 100
            rows.append(row)
    return pd.DataFrame(rows)


def table(ev):
    bins = {"fell 15% or more": ev.move <= -15, "fell 8% to 15%": (ev.move > -15) & (ev.move <= -8), "fell 3% to 8%": (ev.move > -8) & (ev.move <= -3),
            "within 3%": ev.move.abs() < 3, "rose 3% to 8%": (ev.move >= 3) & (ev.move < 8), "rose 8% or more": ev.move >= 8}
    out = {}
    for name, m in bins.items():
        g = ev[m]
        row = {"events": len(g)}
        for n in AHEAD:
            row[f"next{n} median"], row[f"rel{n} median"], row[f"rel{n} >0 %"] = g[f"next{n}"].median(), g[f"rel{n}"].median(), (g[f"rel{n}"].dropna() > 0).mean() * 100
        row["low20 median"] = g.low20.median()
        out[name] = row
    return pd.DataFrame(out).T


def limit_orders(g):
    """A limit order placed below the reaction-day close: how often it filled within 10 days, and what it earned to day 60."""
    out = {}
    for depth in (0, 3, 5, 10):
        hit = g[g.low10 <= -depth] if depth else g
        gain = ((1 + hit.next60 / 100) / (1 - depth / 100) - 1) * 100            # bought at the limit, held to day 60
        out[f"{depth}% below"] = dict(filled=len(hit), of=len(g), **{"filled %": len(hit) / max(len(g), 1) * 100}, **{"to day 60, median": gain.median(), "gained %": (gain.dropna() > 0).mean() * 100,
                                      "worst": gain.min(), "best": gain.max()})
    return pd.DataFrame(out).T


def valuation(symbol, price):
    close = load_bars([symbol], refresh=True)["close"][symbol].dropna()
    sps = load_per_share([symbol])[symbol]["sps"]
    ps = (close / as_of(sps, close.index)).dropna().iloc[-500:]
    now_sps = sps.iloc[-1]
    rank = lambda p: (ps <= p / now_sps).mean() * 100
    print(f"\n{symbol}: last close {close.iloc[-1]:.2f} ({close.index[-1].date()}), sales per share (12 months, latest published {sps.index[-1].date()}) {now_sps:.2f}")
    for label, p in (("last close", close.iloc[-1]), ("given price", price)):
        print(f"  {label} {p:.2f}: price-to-sales {p / now_sps:.1f}, rank {rank(p):.0f} of 100 (plan: 80+ rich, 95+ very rich)")
    for q in (80, 50, 20):
        print(f"  rank {q} is at about {ps.quantile(q / 100) * now_sps:.0f}")
    print(f"  one year ago {close.iloc[-252]:.2f}; 200-day average {close.iloc[-200:].mean():.2f}; 50-day average {close.iloc[-50:].mean():.2f}; 20-day band top {close.iloc[-20:].mean() + close.iloc[-20:].std():.2f}")


def main():
    symbol = sys.argv[1] if len(sys.argv) > 1 else "OKTA"
    price = float(sys.argv[2]) if len(sys.argv) > 2 else None
    got = []
    for s in SYMBOLS:
        try:
            prices([s])
            got.append(s)
        except Exception:
            print("no long prices:", s)
    adj = prices(got)["adj"].loc["2021-06-01":]
    ev = events(adj)
    ev.to_csv("cache/earnings_dip.csv", index=False)
    pd.set_option("display.width", 250, "display.max_rows", 80, "display.float_format", "{:+.1f}".format)
    print(f"{len(ev)} results days, {ev.symbol.nunique()} names, {ev.day.min().date()} to {ev.day.max().date()}")
    print(table(ev).to_string())
    dips = ev[ev.move <= -8]
    print("\nlimit orders after a fall of 8% or more:")
    print(limit_orders(dips).to_string())
    hot = dips[dips.run_up >= 20]
    print(f"\nfalls of 8%+ that came after a rise of 20%+ in the 60 days before ({len(hot)} events): next60 median {hot.next60.median():+.1f}, rel60 median {hot.rel60.median():+.1f}, gained {(hot.next60.dropna() > 0).mean() * 100:.0f}%")
    own = ev[ev.symbol == symbol].sort_values("day")
    print(f"\n{symbol}'s own results days:")
    print(own[["day", "move", "run_up", "next5", "next20", "next60", "rel60", "low20"]].to_string(index=False))
    if price:
        valuation(symbol, price)


if __name__ == "__main__":
    main()
