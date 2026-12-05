"""On a day when no security name can be bought, which core name should take the half-pace buy?

  first   the least stretched core name by P/S rank; a tie goes to the first name in the list (QLYS), day after day
  level   core names within pl.FALLBACK_TIE rank points of the lowest count as level, and the one held least is
          bought (the owner's choice of 2026-12-05)

Past plans of the security names are run both ways with the live settings, for the plan's 23 days and for 60.
Shown: the value at the end and six months later, and how the money spent on the core split between its two names.

Usage: python draft/fallback_check.py
"""
import numpy as np
import pandas as pd

import plan_live as pl
from plan_strategy import build_panels, run_plan
from universe import UNIVERSE


def main():
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
    others = [s for s in symbols if s not in pl.CORE]
    cfgs = {"first": {k: v for k, v in pl.LIVE.items() if k != "fallback_tie"}, "level": pl.LIVE}
    panels = build_panels(symbols)
    idx = panels["close"].index
    for days in (23, 60):
        starts = list(range(idx.searchsorted(pd.Timestamp("2024-01-02")), len(idx) - days, 5))
        rows = {k: [run_plan(panels, pl.CORE, others, i, days, cfg=cfg) for i in starts] for k, cfg in cfgs.items()}
        print(f"\n{len(starts)} plans of {days} days starting {idx[starts[0]].date()} to {idx[starts[-1]].date()}")
        changed = [i for i, (a, b) in enumerate(zip(rows["first"], rows["level"])) if (a["spent"] - b["spent"]).abs().max() > 0.01]
        print(f"  plans where the choice changed an order: {len(changed)} of {len(starts)}")
        for k, rs in rows.items():
            t = pd.DataFrame([dict(end=r["end"], later=r["later"], dip=r["dip"], top=r["spent"][pl.CORE].max() / r["spent"].sum(),
                                   gap=abs(r["spent"][pl.CORE[0]] - r["spent"][pl.CORE[1]]) / r["spent"].sum()) for r in rs])
            sub = t.iloc[changed]
            print(f"  {k:6} all plans: at the end {(t.end.median() - 1) * 100:+6.2f}%   six months later {(t.later.median() - 1) * 100:+6.2f}%   deepest fall {t.dip.median() * 100:+6.2f}%"
                  f"   worst end {(t.end.min() - 1) * 100:+6.2f}%")
            if len(sub):
                print(f"         changed plans: at the end {(sub.end.median() - 1) * 100:+6.2f}%   six months later {(sub.later.median() - 1) * 100:+6.2f}%"
                      f"   larger core name's share of the money spent: median {sub.top.median() * 100:.0f}%, highest {sub.top.max() * 100:.0f}%"
                      f"   gap between the two core names: median {sub.gap.median() * 100:.0f} points")
        d = pd.Series([b["end"] - a["end"] for a, b in zip(rows["first"], rows["level"])]).iloc[changed] * 100
        if len(d):
            later = pd.Series([b["later"] - a["later"] for a, b in zip(rows["first"], rows["level"])]).iloc[changed].dropna() * 100
            print(f"  level minus first in the changed plans: value at the end median {d.median():+.2f} points (from {d.min():+.2f} to {d.max():+.2f}), better in {np.mean(d > 0) * 100:.0f}%;"
                  f" six months later median {later.median():+.2f} points (from {later.min():+.2f} to {later.max():+.2f}), better in {np.mean(later > 0) * 100:.0f}% of {len(later)}")


if __name__ == "__main__":
    main()
