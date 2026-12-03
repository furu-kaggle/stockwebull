"""When nearly every security name is above its band at once: what came next, and did waiting get a better price?

The plan does not buy a name that closed above its +1 sigma band (20-day average plus one standard deviation).
On a day when that blocks every name it could buy, the choice is between buying the less expensive core name
anyway (the plan's last resort) and keeping the cash until a name comes back inside its band.
Measured on the long history (Yahoo prices, 2013-11 on, the plan's 22 security names as far as each existed):

  thrust    a day when at least BREADTH of the names closed above their band and the group's five-day move was
            at least MOVE; a thrust day within GAP trading days of the previous one belongs to the same episode
  after it  the group's and the core's move over the next 5, 10, 20 and 60 trading days from the first day of
            each episode, against all days; and the lowest close in the next LEFT days (the days the plan has left)
  waiting   for each name above its band that day: trading days until it first closed back inside its band, and
            its price on the day after (when the plan would buy it) against its price on the day after the
            thrust (when the last resort would buy it)

  gap days  with --gaps: days when the group opened well above the previous close (Webull bars, about 600 days,
            which carry the opening price): the move from the open to the close, and the days after

  who       with --who: after each episode, which names did better over the next 20 and 60 days: the ones that
            had risen most in the five days before (leaders) or least (laggards); the core; the three names the
            plan moves to; and the core's valuation rank on the day against what the core did next

Usage: python draft/stretched.py [BREADTH MOVE]      e.g. 0.8 0.07
       python draft/stretched.py --who [BREADTH MOVE]
       python draft/stretched.py --gaps [GAP]         e.g. 0.02
"""
import sys

import numpy as np
import pandas as pd

from data import load_bars
from long_history import prices, ps_rank
from universe import UNIVERSE

CORE = ["QLYS", "TENB"]
ESCAPES = ["GEN", "FTNT", "FFIV"]
SECURITY = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
START, GAP, LEFT, AHEAD = "2013-11-01", 10, 12, (5, 10, 20, 60)


def load(refresh=True):
    got = []
    for s in SECURITY:
        try:
            prices([s], refresh=refresh)
            got.append(s)
        except Exception:
            print("no long prices:", s)
    p = prices(got)
    return p["close"].loc[START:], p["adj"].loc[START:]


def state(close):
    band = close.rolling(20).mean() + close.rolling(20).std()
    above = (close > band).where(band.notna())
    return pd.DataFrame({"breadth": above.mean(axis=1), "names": above.notna().sum(axis=1), "move5": (close / close.shift(5) - 1).mean(axis=1)}), above


def episodes(st, breadth, move, min_names=8):
    hit = st.index[(st.breadth >= breadth) & (st.move5 >= move) & (st.names >= min_names)]
    pos = st.index.get_indexer(hit)
    return [d for i, d in enumerate(hit) if i == 0 or pos[i] - pos[i - 1] > GAP]


def ahead(ret, day, n):
    w = ret.loc[day:].iloc[1:n + 1]
    return ((1 + w).prod() - 1) * 100 if len(w) == n else np.nan


def lowest(ret, day, n):
    w = (1 + ret.loc[day:].iloc[1:n + 1]).cumprod()
    return (w.min() - 1) * 100 if len(w) == n else np.nan


def after(ret, days):
    rows = {d: dict(**{f"next{n}": ahead(ret, d, n) for n in AHEAD}, **{f"low{LEFT}": lowest(ret, d, LEFT)}) for d in days}
    return pd.DataFrame(rows).T


def waits(close, adj, above, days, names=None):
    """One row per name above its band on the first day of an episode."""
    rows = []
    for d in days:
        i = close.index.get_loc(d)
        for s in (names or close.columns):
            if s not in above or above[s].iloc[i] != 1 or i + 1 >= len(close):
                continue
            later = above[s].iloc[i + 1:]
            back = np.flatnonzero(later.values == 0)
            if not len(back) or i + 2 + back[0] >= len(close):
                continue
            wait = back[0] + 1                                   # trading days until it closed inside its band again
            now_px, later_px = adj[s].iloc[i + 1], adj[s].iloc[i + 1 + wait]      # the day after each close: when the plan would buy
            rows.append(dict(day=d, symbol=s, wait=wait, later_vs_now=(later_px / now_px - 1) * 100))
    return pd.DataFrame(rows)


def line(name, t, base):
    return (f"  {name:22}" + "".join(f"  next{n}: {t[f'next{n}'].median():+5.1f}% (up {(t[f'next{n}'].dropna() > 0).mean() * 100:3.0f}%; all days {base[f'next{n}'].median():+.1f}%)" for n in AHEAD)
            + f"\n  {'':22}  lowest close in the next {LEFT} days: median {t[f'low{LEFT}'].median():+.1f}%, below the thrust close in {(t[f'low{LEFT}'].dropna() < 0).mean() * 100:.0f}% of episodes, 3%+ below in {(t[f'low{LEFT}'].dropna() <= -3).mean() * 100:.0f}%")


def report(close, adj, st, above, breadth, move, detail=True):
    days = episodes(st, breadth, move)
    ret = adj.pct_change()
    group, core = ret.mean(axis=1), ret[[s for s in CORE if s in ret]].mean(axis=1)
    every = st.index[(st.names >= 8)][::5]                        # all days, every fifth to keep them apart
    print(f"\nbreadth {breadth:.0%}+ and five-day move {move:+.0%} or more: {len(days)} episodes since {st.index[st.names >= 8][0].date()}")
    if not days:
        return
    g, c = after(group, days), after(core, days)
    print(line("the 22 names together", g, after(group, every)))
    print(line("core (QLYS, TENB)", c, after(core, every)))
    w = waits(close, adj, above, days)
    for label, part in (("every name above its band", w), ("core", w[w.symbol.isin(CORE)]), ("GEN, FTNT, FFIV", w[w.symbol.isin(ESCAPES)])):
        if len(part):
            print(f"  waiting, {label} ({len(part)} cases): back inside the band after a median of {part.wait.median():.0f} days (within {LEFT} days in {(part.wait <= LEFT).mean() * 100:.0f}%); "
                  f"price then against buying at once: median {part.later_vs_now.median():+.1f}%, lower in {(part.later_vs_now < 0).mean() * 100:.0f}%, "
                  f"worst {part.later_vs_now.max():+.1f}%, best {part.later_vs_now.min():+.1f}%")
    if detail:
        t = pd.DataFrame({"breadth%": st.breadth.loc[days] * 100, "move5%": st.move5.loc[days] * 100}).join(c.add_prefix("core "))
        byday = w[w.symbol.isin(CORE)].groupby("day").agg(core_wait=("wait", "mean"), core_later_vs_now=("later_vs_now", "mean"))
        print(t.join(byday).to_string())


def who(close, adj, st, breadth=0.8, move=0.07):
    """After a thrust: leaders or laggards, core or the names the plan moves to; and did a rich core do worse?"""
    days = episodes(st, breadth, move)
    move5 = close / close.shift(5) - 1
    rows = []
    for d in days:
        r = move5.loc[d].dropna().sort_values()
        i = adj.index.get_loc(d)
        groups = {"laggards (lower half of the five-day move)": list(r.index[:len(r) // 2]), "leaders (upper half)": list(r.index[len(r) // 2:]),
                  "core": [x for x in CORE if x in r.index], "GEN, FTNT, FFIV": [x for x in ESCAPES if x in r.index]}
        for g, members in groups.items():
            for n in (20, 60):
                if i + n < len(adj) and members:
                    rows.append(dict(day=d, group=g, n=n, move=(adj[members].iloc[i + n] / adj[members].iloc[i] - 1).mean() * 100))
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 250, "display.float_format", "{:+.1f}".format)
    print(f"after {len(days)} episodes (breadth {breadth:.0%}+, five-day move {move:+.0%}+): average move of each group's names")
    print(t.groupby(["n", "group"]).move.agg(median="median", mean="mean", up=lambda x: (x > 0).mean() * 100, worst="min", episodes="count").to_string())
    wide = t[t.n == 60].pivot(index="day", columns="group", values="move")
    print(f"60 days later, leaders ahead of laggards in {(wide['leaders (upper half)'] > wide['laggards (lower half of the five-day move)']).sum()} of {len(wide)}; "
          f"core ahead of GEN, FTNT, FFIV in {(wide['core'] > wide['GEN, FTNT, FFIV']).sum()} of {wide[['core', 'GEN, FTNT, FFIV']].dropna().shape[0]}")
    rank = pd.DataFrame({x: ps_rank(x, close[x]) for x in CORE}).mean(axis=1)             # the core's valuation rank (one name before the second listed)
    ret = adj.pct_change()[CORE].mean(axis=1)
    table = pd.DataFrame({"core rank": rank.reindex(days), "core next20": [ahead(ret, d, 20) for d in days], "core next60": [ahead(ret, d, 60) for d in days]}, index=days).join(wide.add_suffix(" 60"))
    print(table.to_string())
    known = table.dropna(subset=["core rank", "core next60"])
    for label, part in (("core rank 90+", known[known["core rank"] >= 90]), ("core rank below 90", known[known["core rank"] < 90])):
        if len(part):
            print(f"  {label}: {len(part)} episodes, core 60 days later median {part['core next60'].median():+.1f}%, up in {(part['core next60'] > 0).sum()}")


def gaps(level=0.02):
    """Days when the 22 names together opened at least `level` above the previous close."""
    bars = load_bars(SECURITY, refresh=True)
    open_, close = bars["open"][SECURITY], bars["close"][SECURITY]
    gap = (open_ / close.shift(1) - 1).mean(axis=1)
    t = pd.DataFrame({"gap%": gap * 100, "open to close%": (close / open_ - 1).mean(axis=1) * 100, "names lower at the close than the open": (close < open_).sum(axis=1),
                      "next day%": (close.shift(-1) / close - 1).mean(axis=1) * 100, "next 5 days%": (close.shift(-5) / close - 1).mean(axis=1) * 100,
                      "lowest close in 5 days, against the open%": (close.rolling(5).min().shift(-4) / open_ - 1).mean(axis=1) * 100})
    hit = t[gap >= level]
    pd.set_option("display.width", 250, "display.float_format", "{:+.1f}".format)
    print(f"days when the group opened {level:+.0%} or more above the previous close: {len(hit)} of {gap.notna().sum()} days ({gap.dropna().index[0].date()} to {gap.index[-1].date()})")
    print(hit.to_string())
    print(f"open to close: median {hit['open to close%'].median():+.1f}%, lower in {(hit['open to close%'] < 0).mean() * 100:.0f}%; all days median {t['open to close%'].median():+.1f}%")
    part = t[(gap >= level / 2) & (gap < level)]
    print(f"for comparison, gaps of {level / 2:+.1%} to {level:+.0%} ({len(part)} days): open to close median {part['open to close%'].median():+.1f}%, lower in {(part['open to close%'] < 0).mean() * 100:.0f}%")


def main():
    if "--gaps" in sys.argv:
        rest = [a for a in sys.argv[1:] if a != "--gaps"]
        gaps(float(rest[0]) if rest else 0.02)
        return
    args = [float(a) for a in sys.argv[1:] if not a.startswith("--")][:2]
    close, adj = load(refresh="--who" not in sys.argv)
    st, above = state(close)
    if "--who" in sys.argv:
        who(close, adj, st, *args)
        return
    pd.set_option("display.width", 250, "display.float_format", "{:+.1f}".format)
    now = st.iloc[-1]
    print(f"now ({st.index[-1].date()}): {now.breadth:.0%} of {int(now.names)} names above their band, group five-day move {now.move5:+.1%}")
    print("  inside the band: " + (", ".join(s for s in close.columns if above[s].iloc[-1] == 0) or "none"))
    if args:
        report(close, adj, st, above, *args)
    else:
        for breadth, move, detail in ((0.8, 0.07, True), (0.7, 0.05, False), (0.8, 0.0, False), (0.9, 0.07, False)):
            report(close, adj, st, above, breadth, move, detail)


if __name__ == "__main__":
    main()
