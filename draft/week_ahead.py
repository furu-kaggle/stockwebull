"""What the plan would send over the coming days if prices followed a made-up path. Nothing is sent.

The live rules are run day by day (plan_strategy.decide for the security pot; plan_live's pots, turns, waits and
daily floor for the slots) on the real bars up to the latest close, continued with one made-up close a day. In every path all names
move by the same percentage, which is cruder than any real week; the point is to see when the rules change gear.

  flat          every close equals the last real close
  up 1% a day   every name gains 1% a day
  down 1% a day every name loses 1% a day
  down 5% once  every name loses 5% on the first day, then stands still
  down 10% once every name loses 10% on the first day, then stands still

Usage: python draft/week_ahead.py [days] [--sale-first]
  days          how many sessions to look ahead (default 5)
  --sale-first  try the other way of settling a clash: when the spike rule sells a core name on a day the fallback
                would buy it, the sale goes out and the fallback buys the other core name
Writes cache/week_ahead.json.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient
from webull.trade.trade_client import TradeClient

import plan_live as pl
from _client import make_client
from plan_strategy import CFG, build_panels, decide
from universe import UNIVERSE

HERE = os.path.dirname(os.path.abspath(__file__))
PATHS = {"flat": lambda k: 0.0, "up 1% a day": lambda k: 0.01, "down 1% a day": lambda k: -0.01,
         "down 5% once": lambda k: -0.05 if k == 0 else 0.0, "down 10% once": lambda k: -0.10 if k == 0 else 0.0}


def walk(path, bars, symbols, slot_names, state, cash, shares, look, sale_first=False):
    """Run the rules over `look` sessions; the close of session k is the close before it times 1 + path(k)."""
    others, slots = [s for s in symbols if s not in pl.CORE], list(pl.SLOTS)
    cfg = dict(CFG, prefer=pl.PREFER, cap_other=pl.CAP_OTHER / pl.SECURITY_SHARE)
    bars = {f: bars[f].copy() for f in bars}
    last = bars["close"].dropna(how="all").index[-1]
    ahead = pd.bdate_range(last + pd.Timedelta(days=1), periods=look)
    pots, shares, done = dict(pl.settle_pots(state.get("pots"), slots, cash)), shares.copy(), len(state["done_days"])
    days_out = []
    for k, day in enumerate(ahead):
        for f in bars:
            bars[f].loc[day] = np.nan
        panels = build_panels(symbols, bars={f: bars[f][symbols] for f in bars})
        close = bars["close"]
        prev = close.shift(1).loc[day]
        slot_wait = (close[slot_names] / close[slot_names].shift(5) - 1).shift(1).loc[day] >= CFG["jump"]
        days_left = state["days"] - done
        held = float((shares * prev.reindex(shares.index)).sum())
        plain_daily = min((sum(pots.values()) + held) / state["days"], pl.DAILY_CAP_YEN / 2 / state["yen_per_dollar"])
        orders = decide(day, pots["security"], shares.reindex(symbols).fillna(0.0), days_left, plain_daily * pl.SECURITY_SHARE, panels, pl.CORE, others, cfg)
        # A core name the spike rule would sell today (rank, heat, no earnings, above its target weight): decide()
        # lets the fallback buy overwrite that sale, so it is noted here.
        rank = panels["rank"].loc[day]
        value = (shares.reindex(symbols).fillna(0.0) * panels["prev_close"].loc[day])
        spike = {s: round(float(value[s] - value.sum() * CFG["core_share"] / len(pl.CORE)), 2) for s in pl.CORE
                 if rank[s] >= CFG["very_rich"] and panels["z50"].loc[day, s] >= CFG["heat"] and not panels["earnings"].loc[day, s]
                 and value[s] - value.sum() * CFG["core_share"] / len(pl.CORE) >= CFG["min_order"]}
        if sale_first:                                           # the sale goes out; the fallback buys the other core name instead
            for name in [n for n in pl.CORE if n in spike and orders.get(n, 0) > 0]:
                amount, orders[name] = orders[name], -spike[name]
                other = [c for c in pl.CORE if c != name and c not in spike]
                if other:
                    orders[other[0]] = orders.get(other[0], 0.0) + amount
        pot_of = {}
        for s in slots:
            if s in pl.HOLD:
                continue
            names = pl.ROTATE.get(s, [s])
            turn = done % len(names)
            free = [n for n in names[turn:] + names[:turn] if not slot_wait[n] and pd.notna(prev[n])]
            amount = min(pots[s] / max(days_left, 1), pots[s])
            if free and amount >= CFG["min_order"]:
                orders[free[0]], pot_of[free[0]] = amount, s
        floor = pl.DAILY_FLOOR_YEN / state["yen_per_dollar"]
        alone = sum(v for v in orders.values() if v > 0)
        raised = pl.cover(orders, pot_of, pots, floor)           # the other half covers what security could not take
        for name, dollars in raised.items():
            orders[name] += dollars
        blocked = panels["above_band"].loc[day].fillna(False) | (panels["jump"].loc[day] >= CFG["jump"])
        rank = panels["rank"].loc[day]
        for name, dollars in orders.items():                     # filled at the close before, as if the open stood still
            pots[pot_of.get(name, "security")] -= dollars
            shares[name] = shares.get(name, 0.0) + dollars / prev[name]
        done += 1
        days_out.append(dict(day=str(day.date()), orders={n: round(v, 2) for n, v in orders.items()}, total=round(sum(orders.values()), 2),
                             blocked=int(blocked.sum()), free=sorted(s for s in symbols if not blocked[s]),
                             core={s: dict(rank=round(float(rank[s]), 1), blocked=bool(blocked[s])) for s in pl.CORE},
                             waiting=[n for n in slot_names if slot_wait[n]], alone=round(alone, 2), raised={n: round(v, 2) for n, v in raised.items()},
                             floor=round(floor, 2), spike=spike, z50={s: round(float(panels["z50"].loc[day, s]), 2) for s in pl.CORE}))
        for f in ("close", "open"):                              # the made-up close of this session
            bars[f].loc[day] = close.shift(1).loc[day] * (1 + path(k))
    end = bars["close"].loc[ahead[-1]]
    value = (shares * end.reindex(shares.index)).dropna()
    value = value[value > 0.005].sort_values(ascending=False)
    spent = {}
    for d in days_out:
        for n, v in d["orders"].items():
            spent[n] = round(spent.get(n, 0.0) + v, 2)
    return dict(days=days_out, spent=dict(sorted(spent.items(), key=lambda kv: -kv[1])), spent_total=round(sum(spent.values()), 2),
                pots={k: round(v, 2) for k, v in pots.items()}, cash=round(sum(pots.values()), 2), holdings={n: round(v, 2) for n, v in value.items()},
                total=round(float(value.sum()) + sum(pots.values()), 2), days_left=state["days"] - done)


def main():
    sale_first = "--sale-first" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    look = int(args[0]) if args else 5
    state = json.load(open(pl.STATE))
    client = make_client()
    data, trade = DataClient(client), TradeClient(client)
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")] + pl.EXTRA
    slot_names = [t for s in pl.SLOTS for t in pl.ROTATE.get(s, [s])]
    account = trade.account_v2.get_account_list().json()[0]["account_id"]
    positions = trade.account_v2.get_account_position(account).json() or []
    kept = [p["symbol"] for p in positions if p["symbol"] not in symbols + slot_names]      # held from earlier rules, no longer bought
    bars = pl.fresh_bars(data, symbols + slot_names + kept)
    cur = {c["currency"]: c for c in trade.account_v2.get_account_balance(account).json().get("account_currency_assets", [])}
    cash = float(cur.get("USD", {}).get("cash_balance", 0)) + float(cur.get("JPY", {}).get("cash_balance", 0)) / state["yen_per_dollar"]
    shares = pd.Series(0.0, index=symbols + slot_names + kept)
    for pos in positions:
        shares[pos["symbol"]] = float(pos.get("quantity", pos.get("qty", 0)) or 0)
    close = bars["close"][symbols]
    band = close.rolling(20).mean() + close.rolling(20).std(ddof=0)      # the +1 sigma line of the 20-day Bollinger Bands
    gap = pd.DataFrame({"over band %": (close.iloc[-1] / band.iloc[-1] - 1) * 100, "5d move %": (close.iloc[-1] / close.iloc[-6] - 1) * 100}).sort_values("over band %")
    out = dict(as_of=str(bars["close"].dropna(how="all").index[-1].date()), cash=round(cash, 2), rate=state["yen_per_dollar"],
               gap={n: {k: round(float(v), 1) for k, v in row.items()} for n, row in gap.iterrows()},
               paths={name: walk(path, bars, symbols, slot_names, state, cash, shares, look, sale_first) for name, path in PATHS.items()})
    os.makedirs(os.path.join(HERE, "cache"), exist_ok=True)
    json.dump(out, open(os.path.join(HERE, "cache", "week_ahead.json"), "w"), ensure_ascii=False, indent=1)
    print(f"prices as of {out['as_of']}   cash ${cash:.2f}   {look} sessions ahead")
    print("how far each security name closed above its band (it is bought again below 0), and its five-day move:")
    print(gap.round(1).T.to_string())
    for name, w in out["paths"].items():
        print(f"\n== {name}: spent ${w['spent_total']:.2f} (about {w['spent_total'] * out['rate']:,.0f} yen), cash left ${w['cash']:.2f} with {w['days_left']} days to go, total ${w['total']:.2f}")
        for d in w["days"]:
            core = "  ".join(f"{s} rank {c['rank']:.0f}{' blocked' if c['blocked'] else ''}" for s, c in d["core"].items())
            print(f"  {d['day']}  ${d['total']:6.2f}  blocked {d['blocked']:2d} of {len(symbols)}  [{core}]  " + ", ".join(f"{n} {v:.2f}" for n, v in d["orders"].items())
                  + (f"   waiting: {', '.join(d['waiting'])}" if d["waiting"] else "") + (f"   rules alone {d['alone']:.2f}" if d["raised"] else "")
                  + (f"   spike rule on {d['spike']}" if d["spike"] else ""))
        print("  by name:", ", ".join(f"{n} {v:.2f}" for n, v in w["spent"].items()))
        print("  pots left:", ", ".join(f"{k} {v:.2f}" for k, v in w["pots"].items()))
        top = list(w["holdings"].items())[:4]
        print("  largest holdings at the end:", ", ".join(f"{n} {v:.2f} ({v / w['total'] * 100:.0f}%)" for n, v in top))


if __name__ == "__main__":
    main()
