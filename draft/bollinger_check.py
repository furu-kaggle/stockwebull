"""Does it matter whether the plan's two price checks are computed the way charts draw Bollinger Bands?

  before  no buying above the 20-day average plus one standard deviation (divided by N-1); the sell rule's heat is
          the z-score of the log price against its 50 days
  after   the same two lines as Bollinger Bands: 20 days at +1 sigma, 50 days at +2 sigma, on plain closes with the
          deviation divided by N

Past plans of the security names are run both ways with the live settings (the preferred names and the cap on one
name outside the core), for the plan's 23 days and for 60.

Usage: python draft/bollinger_check.py
"""
import numpy as np
import pandas as pd

import plan_live as pl
from plan_strategy import CFG, build_panels, run_plan
from universe import UNIVERSE


def main():
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
    others = [s for s in symbols if s not in pl.CORE]
    cfg = dict(CFG, prefer=pl.PREFER, cap_other=pl.CAP_OTHER / pl.SECURITY_SHARE)
    panels = {"before": build_panels(symbols, standard=False), "after": build_panels(symbols, standard=True)}
    idx = panels["after"]["close"].index
    known = panels["before"]["z50"].notna() & panels["after"]["z50"].notna()
    block = {k: (p["above_band"].fillna(False) | (p["jump"] >= CFG["jump"]))[known] for k, p in panels.items()}
    heat = {k: (p["z50"] >= CFG["heat"])[known] for k, p in panels.items()}
    n = int(known.sum().sum())
    differ = lambda pair: ((pair['before'] != pair['after']) & known).sum().sum()        # days outside `known` are empty in both
    print(f"{idx[0].date()} to {idx[-1].date()}, {len(symbols)} names, {n:,} name-days")
    print(f"no-buy days: before {int(block['before'].sum().sum()):,}, after {int(block['after'].sum().sum()):,}, different on {int(differ(block)):,} ({differ(block) / n * 100:.2f}%)")
    print(f"days above the 50-day +2 sigma line: before {int(heat['before'].sum().sum()):,}, after {int(heat['after'].sum().sum()):,}, different on {int(differ(heat)):,} ({differ(heat) / n * 100:.2f}%)")
    for days in (23, 60):
        starts = list(range(idx.searchsorted(pd.Timestamp("2024-01-02")), len(idx) - days, 5))
        rows = {k: [run_plan(p, pl.CORE, others, i, days, cfg=cfg) for i in starts] for k, p in panels.items()}
        print(f"\n{len(starts)} plans of {days} days starting {idx[starts[0]].date()} to {idx[starts[-1]].date()}")
        for k, rs in rows.items():
            t = pd.DataFrame([{f: r[f] for f in ("end", "later", "dip", "orders", "sells", "cash_end")} for r in rs])
            print(f"  {k:6}  at the end {(t.end.median() - 1) * 100:+6.2f}%   six months later {(t.later.median() - 1) * 100:+6.2f}%   deepest fall {t.dip.median() * 100:+6.2f}%"
                  f"   worst end {(t.end.min() - 1) * 100:+6.2f}%   orders a day {t.orders.mean():.2f}   plans with a sale {np.mean(t.sells > 0) * 100:.0f}% (sales {int(t.sells.sum())})")
        d = pd.Series([a["end"] - b["end"] for a, b in zip(rows["after"], rows["before"])]) * 100
        print(f"  after minus before, value at the end: median {d.median():+.2f} points, from {d.min():+.2f} to {d.max():+.2f}; the same to 0.1 point in {np.mean(d.abs() < 0.1) * 100:.0f}% of plans")


if __name__ == "__main__":
    main()
