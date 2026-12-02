"""How much of the trading is in small orders, and is that share rising?

Reads the order flow stored in D1 by flow_sync.py (dollars bought and sold in large, medium and small orders,
as Webull classifies them). Small orders are the nearest thing here to individuals' trades, but not the same:
large investors also split their orders into small pieces.

For each name:
  share   small orders as a share of all the dollars traded that day
  lean    small-order buying minus selling, as a share of small-order trading (+ means small orders were buying)
  the last three days against the days before, next to the price move over the same days
"crowding" marks a name where the dollars in small orders are 1.5 times their earlier level or more while the
price rose 10% or more in five days: expectations may be running ahead. (The share alone misleads: it also
rises when large orders simply go quiet, and falls on a day with one big block.)

With --test, also checks in the stored days whether the share or the lean said anything about the next days.

Usage: python draft/flow_small.py [--test]
"""
import sys

import numpy as np
import pandas as pd

from d1_sync import run
from data import load_bars
from universe import UNIVERSE

SECURITY = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
RECENT = 3


def load():
    rows, offset = [], 0
    while True:
        part = run(f"SELECT symbol, date, large_in, large_out, medium_in, medium_out, small_in, small_out FROM capital_flow ORDER BY date, symbol LIMIT 1000 OFFSET {offset}")["results"]
        rows += part
        offset += 1000
        if len(part) < 1000:
            break
    t = pd.DataFrame(rows)
    t["date"] = pd.to_datetime(t.date)
    t["all"] = t[["large_in", "large_out", "medium_in", "medium_out", "small_in", "small_out"]].sum(axis=1)
    t["small"] = t.small_in + t.small_out
    t["share"] = t.small / t["all"] * 100
    t["lean"] = (t.small_in - t.small_out) / t.small * 100
    t["large_lean"] = (t.large_in - t.large_out) / (t.large_in + t.large_out).replace(0, np.nan) * 100
    return t


def by_name(t, close):
    rows = {}
    for s, g in t.groupby("symbol"):
        g = g.sort_values("date")
        if len(g) <= RECENT + 2 or s not in close:
            continue
        now, before = g.iloc[-RECENT:], g.iloc[:-RECENT]
        px = close[s].dropna()
        px = px.loc[:g.date.iloc[-1]]
        rows[s] = dict(days=len(g), share_before=before.small.sum() / before["all"].sum() * 100, share_now=now.small.sum() / now["all"].sum() * 100,
                       lean_before=(before.small_in.sum() - before.small_out.sum()) / before.small.sum() * 100, lean_now=(now.small_in.sum() - now.small_out.sum()) / now.small.sum() * 100,
                       small_m_a_day=now.small.mean() / 1e6, small_vs_before=now.small.mean() / before.small.mean(), move_3d=(px.iloc[-1] / px.iloc[-1 - RECENT] - 1) * 100,
                       move_5d=(px.iloc[-1] / px.iloc[-6] - 1) * 100)
    out = pd.DataFrame(rows).T
    out["ratio"] = out.share_now / out.share_before
    out["crowding"] = (out.small_vs_before >= 1.5) & (out.move_5d >= 10)
    return out


def by_day(t, names, close):
    g = t[t.symbol.isin(names)]
    day = g.groupby("date").agg(small=("small", "sum"), all_=("all", "sum"), small_in=("small_in", "sum"), small_out=("small_out", "sum"), share_median=("share", "median"))
    ret = close[[n for n in names if n in close]].pct_change().mean(axis=1) * 100
    return pd.DataFrame({"share": day.small / day.all_ * 100, "share_median": day.share_median, "lean": (day.small_in - day.small_out) / day.small * 100,
                         "small_$m": day.small / 1e6, "all_$m": day.all_ / 1e6, "group_move": ret.reindex(day.index)})


def test(t, close):
    """Rank correlation, across names and days, of today's reading with the move that followed."""
    ret = close.pct_change()
    rows = []
    for s, g in t[t.symbol.isin(SECURITY)].groupby("symbol"):
        g = g.sort_values("date").set_index("date")
        px = close[s].dropna()
        rows.append(pd.DataFrame({"share_dev": g.share / g.share.expanding().mean().shift(1) - 1, "lean": g.lean, "large_lean": g.large_lean, "same_day": ret[s].reindex(g.index) * 100,
                                  "next1": (px.shift(-1) / px - 1).reindex(g.index) * 100, "next3": (px.shift(-3) / px - 1).reindex(g.index) * 100}).assign(symbol=s))
    d = pd.concat(rows)
    d[["next1", "next3", "same_day"]] = d[["next1", "next3", "same_day"]].sub(d.groupby(level=0)[["next1", "next3", "same_day"]].transform("mean"))     # against the group that day
    out = {}
    for x in ("share_dev", "lean", "large_lean"):
        out[x] = {y: d[[x, y]].dropna().corr(method="spearman").iloc[0, 1] for y in ("same_day", "next1", "next3")}
        out[x]["n"] = len(d[[x, "next1"]].dropna())
    return pd.DataFrame(out).T


def report(with_test=False):
    t = load()
    names = sorted(t.symbol.unique())
    close = load_bars(names, refresh=True)["close"]
    pd.set_option("display.width", 230, "display.max_rows", 60, "display.float_format", "{:.1f}".format)
    print(f"small orders, {t.date.min().date()} to {t.date.max().date()} ({t.date.nunique()} days); last {RECENT} days against the days before")
    out = by_name(t, close)
    cols = ["share_before", "share_now", "ratio", "lean_before", "lean_now", "small_m_a_day", "small_vs_before", "move_3d", "move_5d", "crowding"]
    sec = out.loc[[s for s in SECURITY if s in out.index]].sort_values("ratio", ascending=False)
    print("\nsecurity names"); print(sec[cols].to_string())
    rest = out.loc[[s for s in out.index if s not in SECURITY]].sort_values("ratio", ascending=False)
    print("\nother names (quantum and the rest)"); print(rest[cols].to_string())
    print("\nthe 22 security names together, by day"); print(by_day(t, SECURITY, close).to_string())
    flagged = out[out.crowding].index.tolist()
    print("\ncrowding (small-order dollars 1.5x or more and up 10%+ in five days):", ", ".join(flagged) or "none")
    if with_test:
        print("\ndid it say anything? rank correlation with the move against the group (22 names, stored days)"); print(test(t, close).round(2).to_string())
    return out


def brief(watch=()):
    """A few lines for the daily summary: the group today, the names flagged, and the names we hold or buy."""
    t = load()
    close = load_bars(sorted(t.symbol.unique()))["close"]
    day = by_day(t, SECURITY, close)
    last, before = day.iloc[-1], day.iloc[:-1]
    print(f"small orders, 22 security names, {day.index[-1].date()}: median share {last.share_median:.0f}% (earlier days {before.share_median.median():.0f}%), "
          f"lean {last.lean:+.1f}% (earlier {before.lean.median():+.1f}%), dollars {last['small_$m'] / before['small_$m'].median():.1f}x the usual day")
    out = by_name(t, close)
    flagged = out[out.crowding]
    print("  crowding (small-order dollars 1.5x+ and up 10%+ in five days): " + (", ".join(f"{s} ({r.small_vs_before:.1f}x, {r.move_5d:+.0f}%)" for s, r in flagged.iterrows()) or "none"))
    for s in watch:
        if s in out.index:
            r = out.loc[s]
            print(f"  {s:5} share {r.share_before:.0f}% -> {r.share_now:.0f}%, lean {r.lean_before:+.0f}% -> {r.lean_now:+.0f}%, small dollars {r.small_vs_before:.1f}x, five days {r.move_5d:+.1f}%")


if __name__ == "__main__":
    report("--test" in sys.argv)
