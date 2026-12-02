"""Where should money go when the security core is rich: defense, bigger and calmer security names, or outside?

Three questions, all on the long history (Yahoo prices, dividends included; the core's state from long_history):
  1. each destination by itself: yearly swing, how it moves with the core, the seven sell-offs, and the year after
     each spell in which the core was rich (one row per spell, so 13 or so separate cases)
  2. inside security: at each date, split the security names that existed into the calmer half and the wilder
     half by their swing over the year before, and compare the two baskets the same way
  3. where each destination stands now (size, swing, five-day move, the plan's valuation rank where it exists)

Usage: python draft/rebalance_dest.py
"""
import numpy as np
import pandas as pd

from diversify_rich import spells
from lineup import WINDOWS
from long_history import prices, ps_rank
from universe import UNIVERSE

CORE = ["QLYS", "TENB"]
SECURITY = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
DEST = {"defense: NOC": ["NOC"], "defense: NOC LMT GD": ["NOC", "LMT", "GD"], "security, big: PANW FTNT CHKP": ["PANW", "FTNT", "CHKP"], "security, calm: GEN FFIV AKAM CHKP": ["GEN", "FFIV", "AKAM", "CHKP"],
        "network giant: CSCO": ["CSCO"], "security fund: CIBR": ["CIBR"], "drinks, restaurants: PEP MCD": ["PEP", "MCD"], "7-10y Treasuries: IEF": ["IEF"], "gold: GLD": ["GLD"],
        "S&P 500": ["SPY"], "Nasdaq 100": ["QQQ"]}
START = "2013-11-01"


def load():
    names = sorted(set(SECURITY + ["CSCO", "CIBR"] + [s for v in DEST.values() for s in v]))
    got = []
    for s in names:
        try:
            prices([s])
            got.append(s)
        except Exception:
            print("no long prices:", s)
    p = prices(got)
    rank = pd.DataFrame({s: ps_rank(s, p["close"][s]) for s in CORE}).mean(axis=1).dropna()       # the core's state: both names once both exist
    return p["adj"].loc[START:].ffill(limit=3), rank.loc[START:]


def rich_starts(rank, level=80):
    return [rank.index[a] for a, _ in spells(rank >= level)]


def after(ret, day, n=250):
    w = ret.loc[day:].iloc[1:n + 1]
    return ((1 + w).prod() - 1) * 100 if len(w) >= n * 0.9 else np.nan


def low_point(ret, day, n=250):
    w = (1 + ret.loc[day:].iloc[1:n + 1]).cumprod()
    return (w.min() - 1) * 100 if len(w) >= n * 0.9 else np.nan


def measure(r, core, starts):
    r3 = r.dropna().iloc[-750:]
    row = dict(swing=r3.std() * np.sqrt(252) * 100, with_core=r3.corr(core.reindex(r3.index)))
    falls = {k: ((1 + r.loc[a:z]).prod() - 1) * 100 for k, (a, z) in WINDOWS.items() if r.loc[:a].notna().sum() > 20}
    row.update(falls_avg=np.mean(list(falls.values())), falls_up=sum(v > 0 for v in falls.values()), falls_n=len(falls), **{"AI rout": falls.get("AI rout 2026", np.nan), "2025-26": falls.get("2025-07..2026-04", np.nan)})
    year = pd.Series({d: after(r, d) for d in starts if r.loc[:d].notna().sum() > 20}).dropna()
    core_year = pd.Series({d: after(core, d) for d in year.index})
    low = pd.Series({d: low_point(r, d) for d in year.index})
    row.update(rich_n=len(year), rich_year=year.mean(), rich_median=year.median(), beat_core=int((year > core_year).sum()), rich_worst=year.min(), rich_low=low.mean())
    return row


def calm_and_wild(adj, min_names=6):
    """Daily returns of the calmer half and the wilder half of the security names, re-sorted every 21 days by the swing of the year before."""
    ret = adj[[s for s in SECURITY if s in adj]].pct_change()
    vol = ret.rolling(252, min_periods=200).std()
    calm, wild, last = {}, {}, None
    for i, day in enumerate(ret.index):
        if last is None or i % 21 == 0:
            v = vol.loc[day].dropna()
            if len(v) >= min_names:
                order = v.sort_values().index
                last = (list(order[:len(order) // 2]), list(order[len(order) // 2:]))
        if last:
            nxt = ret.index[i + 1] if i + 1 < len(ret) else None
            if nxt is not None:
                calm[nxt], wild[nxt] = ret.loc[nxt, last[0]].mean(), ret.loc[nxt, last[1]].mean()
    return pd.Series(calm), pd.Series(wild), last


def main():
    adj, rank = load()
    ret = adj.pct_change()
    core = ret[CORE].mean(axis=1)
    starts = rich_starts(rank)
    pd.set_option("display.width", 250, "display.float_format", "{:+.1f}".format)
    print(f"core rich spells (rank 80+): {len(starts)}; the core a year after each: " + ", ".join(f"{d.date()} {after(core, d):+.0f}%" for d in starts if not np.isnan(after(core, d))))
    rows = {"core: QLYS TENB": measure(core, core, starts)}
    for name, members in DEST.items():
        rows[name] = measure(ret[[m for m in members if m in ret]].mean(axis=1), core, starts)
    calm, wild, last = calm_and_wild(adj)
    rows["security, calmer half (re-sorted monthly)"], rows["security, wilder half"] = measure(calm, core, starts), measure(wild, core, starts)
    t = pd.DataFrame(rows).T
    print(t[["swing", "with_core", "falls_avg", "falls_up", "falls_n", "2025-26", "AI rout", "rich_n", "rich_year", "rich_median", "beat_core", "rich_worst", "rich_low"]].to_string())
    print("\ncalmer half now:", ", ".join(last[0])); print("wilder half now:", ", ".join(last[1]))
    both = pd.DataFrame({"calm": calm, "wild": wild, "core": core}).dropna()
    years = len(both) / 252
    print(f"\nwhole period {both.index[0].date()} to {both.index[-1].date()}: growth a year " + ", ".join(f"{k} {((1 + both[k]).prod() ** (1 / years) - 1) * 100:+.1f}%" for k in both)
          + "; deepest fall " + ", ".join(f"{k} {(((1 + both[k]).cumprod() / (1 + both[k]).cumprod().cummax()) - 1).min() * 100:+.0f}%" for k in both))
    vol = ret[[s for s in SECURITY if s in ret]].iloc[-252:].std() * np.sqrt(252) * 100
    print("\nswing over the last year, security names:", ", ".join(f"{s} {v:.0f}" for s, v in vol.sort_values().items()))
    t.to_csv("cache/rebalance_dest.csv")


if __name__ == "__main__":
    main()
