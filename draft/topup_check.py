"""Would it pay to look again during the day and buy more when a name comes back under its line?

The live plan decides once, before the open, from the closes of the day before. A security name whose close was
above the +1 sigma line of its 20-day Bollinger Bands (or that jumped 15% in five days) is not bought that day.
The owner's idea of 2026-12-05: look several times a day, and each time such a name is found back under its line
at the price of that moment, buy one more step, up to the daily cap.

  checks     five a day, at the close of the hourly bars that end 10:30, 11:30, 12:30, 13:30 and 14:30 in New York
  under      the price of that moment is at or below the +1 sigma line drawn with it as today's close (as a live
             chart draws it), and is less than 15% above the close five sessions back
  step       a check that finds a name the morning could not buy, and that the rules would buy now, buys STEP of
             the plain daily amount in those names (plan_live.step_orders, the function the live plan uses: at
             most three names, in the rules' proportions); the whole day stays within twice the plain daily
             amount, as the daily cap of 9,000 yen is twice 4,300

Part 1 counts how often a blocked name comes back under its line during the day and what that price was worth
against the next morning's open (where the once-a-day rule buys, if the close stayed under the line).
Part 2 runs past plans of the security names with and without the steps (live settings; security only, so the
plain daily amount stands for the security half of a real day).

Hourly bars reach back about six months, so this is one stretch of market, not a long history.

Usage: python draft/topup_check.py
"""
import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

import plan_live as pl
from _client import make_client
from plan_strategy import CAPITAL, CFG, SLIP, build_panels, decide
from universe import UNIVERSE

CHECKS = ["09:30", "10:30", "11:30", "12:30", "13:30"]         # start of the hourly bars whose close is a check
STEP = 0.4                                                     # one step as a share of the plain daily amount (1,700 of 4,300 yen)


def hourly(data, symbols):
    """Price at each check: {symbol: table of days x checks}."""
    out = {}
    for sym in symbols:
        t = pd.DataFrame(data.market_data.get_history_bar(sym, "US_STOCK", "M60", count="1200", trading_sessions=["RTH"]).json()["result"][0]["result"])
        start = pd.to_datetime(t.time, utc=True).dt.tz_convert("America/New_York")
        t = t.assign(day=start.dt.normalize().dt.tz_localize(None), at=start.dt.strftime("%H:%M"), close=t.close.astype(float))
        out[sym] = t[t["at"].isin(CHECKS)].pivot(index="day", columns="at", values="close")[CHECKS]
    return out


at_check = pl.at_price                                         # the tables `decide` reads, as if the price of the check were today's close


def plan(panels, close, checks, core, others, start, days, cfg, steps):
    """One plan of `days` sessions; with `steps`, the five checks may add to the day. Returns end value and counts."""
    idx, symbols = close.index, list(close.columns)
    shares, cash, plain = pd.Series(0.0, index=symbols), CAPITAL, CAPITAL / days
    n_steps, step_days, spent_steps, half = 0, 0, 0.0, np.nan

    def buy(sym, dollars, price):
        nonlocal cash
        dollars = min(dollars, cash)
        if dollars > 0 and price > 0:
            shares[sym] += dollars / (price * (1 + SLIP))
            cash -= dollars

    for k in range(days):
        day = idx[start + k]
        today, by_name = 0.0, {}
        for sym, amount in decide(day, cash, shares, days - k, plain, panels, core, others, cfg).items():
            px = panels["open"].loc[day, sym]
            if np.isnan(px):
                continue
            if amount > 0:
                buy(sym, amount, px)
                today += amount
                by_name[sym] = amount
            else:
                qty = min(-amount / px, shares[sym])
                shares[sym] -= qty
                cash += qty * px * (1 - SLIP)
        if k == days // 2:
            half = 1 - cash / CAPITAL                             # how much had been spent before this day's steps
        if not steps or day not in checks.index.get_level_values(0):
            continue
        stepped = False
        for at in CHECKS:
            price = checks.loc[(day, at)]
            room = min(2 * plain - today, STEP * plain, cash)
            if room < cfg["min_order"]:
                break
            limit = pl.day_limits(others, today, by_name, cfg["cap_other"])        # one name outside the core within its share of the day
            buys = pl.step_orders(day, cash, shares, days - k, plain, panels, close, price, others, room, limit=limit)      # the live function
            if not buys:
                continue
            for sym, amount in buys.items():
                buy(sym, amount, price[sym])
                by_name[sym] = by_name.get(sym, 0.0) + amount
            today += sum(buys.values())
            spent_steps += sum(buys.values())
            n_steps += 1
            stepped = True
        step_days += stepped
    end = idx[start + days - 1]
    return dict(end=(cash + (shares * close.loc[end]).sum()) / CAPITAL, cash=cash / CAPITAL, steps=n_steps, step_days=step_days, by_steps=spent_steps / CAPITAL, half=half)


def main():
    data = DataClient(make_client())
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
    others = [s for s in symbols if s not in pl.CORE]
    bars = pl.fresh_bars(data, symbols)
    panels = build_panels(symbols, bars=bars)
    close, open_ = bars["close"], bars["open"]
    px = hourly(data, symbols)
    days = sorted(set.intersection(*[set(t.dropna().index) for t in px.values()]) & set(close.index[25:]))
    checks = pd.concat({d: pd.DataFrame({s: px[s].loc[d] for s in symbols}) for d in days})        # (day, check) x symbol
    print(f"{len(symbols)} names, {len(days)} sessions with hourly bars, {days[0].date()} to {days[-1].date()}")

    # Part 1: a name blocked in the morning that comes back under its line at a check.
    rows = []
    band = close.rolling(20).mean() + close.rolling(20).std(ddof=0)
    for d in days[:-1]:
        i = close.index.get_loc(d)
        blocked = panels["above_band"].loc[d].fillna(False) | (panels["jump"].loc[d] >= CFG["jump"])
        under = pd.DataFrame({at: ~at_check(panels, close, d, checks.loc[(d, at)])["above_band"].iloc[0]
                              & (checks.loc[(d, at)] / close.iloc[i - 5] - 1 < CFG["jump"]) for at in CHECKS})
        nxt = close.index[i + 1]
        for s in symbols:
            if not blocked[s]:
                continue
            hits = [at for at in CHECKS if under.loc[s, at]]
            row = dict(day=d, name=s, checks=len(hits))
            if hits:
                p = checks.loc[(d, hits[0]), s]
                stays = close.loc[d, s] <= band.loc[d, s] and close.loc[d, s] / close.iloc[i - 5][s] - 1 < CFG["jump"]
                row.update(first=hits[0], to_close=close.loc[d, s] / p - 1, to_next_open=open_.loc[nxt, s] / p - 1, bought_next_morning=bool(stays),
                           to_5d=close.iloc[min(i + 5, len(close) - 1)][s] / p - 1)
            rows.append(row)
    t = pd.DataFrame(rows)
    hit = t[t.checks > 0]
    print(f"\nPart 1. name-days blocked in the morning: {len(t):,} ({len(t) / (len(days) - 1) / len(symbols) * 100:.0f}% of all name-days)")
    print(f"  back under the line at one check or more: {len(hit):,} ({len(hit) / len(t) * 100:.0f}%); checks under the line on those days: {hit.checks.mean():.1f} of {len(CHECKS)}")
    print(f"  sessions with at least one such name: {hit.day.nunique()} of {len(days) - 1} ({hit.day.nunique() / (len(days) - 1) * 100:.0f}%)")
    for label, part in (("all", hit), ("close stayed under the line (bought next morning anyway)", hit[hit.bought_next_morning == True]),
                        ("close went back above the line (not bought next morning)", hit[hit.bought_next_morning == False])):
        if len(part):
            print(f"  {label}: {len(part)}   price at the check to that day's close {part.to_close.mean() * 100:+.2f}% (median {part.to_close.median() * 100:+.2f}%)"
                  f"   to the next open {part.to_next_open.mean() * 100:+.2f}% (median {part.to_next_open.median() * 100:+.2f}%, cheaper at the check in {np.mean(part.to_next_open > 0) * 100:.0f}%)"
                  f"   five sessions later {part.to_5d.mean() * 100:+.2f}%")
    core = hit[hit.name.isin(pl.CORE)]
    print(f"  the two core names: blocked {int(t.name.isin(pl.CORE).sum())} name-days, back under the line on {len(core)}")

    # Part 3 (speed): on a morning when nothing in security can be bought, how often does a check find something?
    zero, rows = pd.Series(0.0, index=symbols), []
    for d in days:
        info = {}
        decide(d, CAPITAL, zero, 10, CAPITAL / 23, panels, pl.CORE, others, pl.LIVE, info)
        blocked = panels["above_band"].loc[d].fillna(False) | (panels["jump"].loc[d] >= CFG["jump"])
        hits, core_hits = 0, 0
        for at in CHECKS:
            now = {}
            orders = decide(d, CAPITAL, zero, 10, CAPITAL / 23, at_check(panels, close, d, checks.loc[(d, at)]), pl.CORE, others, pl.LIVE, now)
            new = [s for s, v in orders.items() if v > 0 and blocked[s]] if "fallback" not in now else []
            hits += bool(new)
            core_hits += any(s in pl.CORE for s in new)
        rows.append(dict(day=d, nothing="fallback" in info, hits=hits, core_hits=core_hits, blocked=int(blocked.sum())))
    m = pd.DataFrame(rows)
    none, some = m[m.nothing], m[~m.nothing]
    print(f"\nPart 3. mornings with nothing to buy in security: {len(none)} of {len(m)} sessions ({len(none) / len(m) * 100:.0f}%)")
    if len(none):
        print(f"  of those, a check found a name to buy on {int((none.hits > 0).sum())} ({np.mean(none.hits > 0) * 100:.0f}%); checks that did, on those days: {none.hits[none.hits > 0].mean():.1f} of {len(CHECKS)}")
    print(f"  other mornings: {len(some)}; a check found a name the morning could not buy on {int((some.hits > 0).sum())} ({np.mean(some.hits > 0) * 100:.0f}%)")
    print(f"  all sessions with at least one step: {int((m.hits > 0).sum())} ({np.mean(m.hits > 0) * 100:.0f}%); with a core name among them: {int((m.core_hits > 0).sum())}")

    # Part 2: past plans with and without the steps.
    first = close.index.get_loc(days[0])
    for length in (23, 10):
        starts = list(range(first, close.index.get_loc(days[-1]) - length + 2, 3))
        a = pd.DataFrame([plan(panels, close, checks, pl.CORE, others, i, length, pl.LIVE, False) for i in starts])
        b = pd.DataFrame([plan(panels, close, checks, pl.CORE, others, i, length, pl.LIVE, True) for i in starts])
        d = (b.end - a.end) * 100
        print(f"\nPart 2. {len(starts)} plans of {length} sessions starting {close.index[starts[0]].date()} to {close.index[starts[-1]].date()}")
        print(f"  once a day : value at the end {(a.end.median() - 1) * 100:+.2f}% (worst {(a.end.min() - 1) * 100:+.2f}%)   cash left unspent {a.cash.median() * 100:.0f}% (most {a.cash.max() * 100:.0f}%)")
        print(f"  with steps : value at the end {(b.end.median() - 1) * 100:+.2f}% (worst {(b.end.min() - 1) * 100:+.2f}%)   cash left unspent {b.cash.median() * 100:.0f}% (most {b.cash.max() * 100:.0f}%)"
              f"   steps a plan {b.steps.median():.0f} (most {b.steps.max()}), on {b.step_days.median():.0f} days, {b.by_steps.median() * 100:.0f}% of the money")
        print(f"  with steps minus once a day: median {d.median():+.2f} points, from {d.min():+.2f} to {d.max():+.2f}, better in {np.mean(d > 0) * 100:.0f}% of plans")
        slow = a.cash > 0.01                                     # plans the once-a-day rule could not finish
        print(f"  speed: spent by the middle of the plan, once a day {a.half.median() * 100:.0f}%, with steps {b.half.median() * 100:.0f}%;"
              f" plans that ended with more than 1% unspent: {int(slow.sum())} once a day (on average {a.cash[slow].mean() * 100:.1f}% left), {int((b.cash > 0.01).sum())} with steps"
              f" (those same plans: {b.cash[slow].mean() * 100:.1f}% left)")


if __name__ == "__main__":
    main()
