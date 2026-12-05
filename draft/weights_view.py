"""The plan's weights as numbers for one page: how the cash is divided into pots, how each pot picks its names, how
much a day spends, and where that leaves the account.

  design    the shape the owner set: security 50%, five slots of 10%; the names each pot may buy
  states    the security pot's rule (plan_strategy.decide) run on four made-up mornings with today's pot and days
            left: the core cheap, ordinary, rich, and nothing buyable. The dollars and names are what the rule returns
  next      the next session's real orders (the same steps as plan_live.py; nothing is sent), and beside them the
            ordinary morning: the security pot in its ordinary state and every slot buying
  calendar  the slots that take turns: who would be bought on each remaining day if prices stood still
  now       holdings by name at the latest close and the cash left in each pot
  ahead     the last day of the plan if every morning looked like the next one: what is bought, what stays in cash

Writes cache/weights_view.json and puts the same JSON into research/weight_strategy.html (between the data markers).
The page is published from that file; after running this, publish it again.
Usage: python draft/weights_view.py [YYYY-MM-DD]     (the next session; default: the next weekday)
"""
import json
import os
import re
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
OUT = os.path.join(HERE, "cache", "weights_view.json")
PAGE = os.path.join(HERE, "research", "weight_strategy.html")
LABEL = {"security": "セキュリティ", "NOC": "防衛", "MCD": "外食", "PEP": "飲料", "quantum": "量子", "pqc": "耐量子の部品"}
STAND_INS = ["GEN", "FTNT", "FFIV"]            # the other security names the made-up mornings may move to


def made_up(core_rank, blocked):
    """Panels for one made-up morning: every name at the given P/S rank, blocked or not, quality known and good."""
    day, names = pd.Timestamp("2000-01-03"), pl.CORE + STAND_INS
    row = lambda v: pd.DataFrame([[v] * len(names)], index=[day], columns=names)
    rank = row(50.0)
    rank[pl.CORE] = core_rank
    return day, dict(rank=rank, z50=row(0.0), above_band=row(blocked), jump=row(0.0), earnings=row(False), quality=row(True), prev_close=row(100.0))


def states(pot, days_left, plain_daily, held):
    cfg = pl.LIVE
    out = []
    for key, label, note, core_rank, blocked in (
            ("cheap", "軸が割安", "軸の2つが自分の2年で下から2割以内。量を2倍にする（上限あり）", 15.0, False),
            ("normal", "ふつう", "軸に8割、ほかの1銘柄に2割", 50.0, False),
            ("rich", "軸が割高", "軸が上から2割以内。軸は半分に減らし、ほかの3銘柄に分ける", 85.0, False),
            ("none", "買えるものが無い", "全部がボリンジャーバンド（20日）の +1σ より上か、急騰のあと。軸のうち順位の低いほう（差が5以内なら持ち高の少ないほう）を半分の量で買う", 100.0, True)):
        day, panels = made_up(core_rank, blocked)
        shares = pd.Series({s: held.get(s, 0.0) / 100.0 for s in pl.CORE + STAND_INS})      # the real core holdings at the made-up price of 100: they settle which core name the last state buys
        orders = decide(day, pot, shares, days_left, plain_daily, panels, pl.CORE, STAND_INS, cfg)
        out.append(dict(key=key, label=label, note=note, total=round(sum(orders.values()), 2),
                        parts=[dict(name=s, core=s in pl.CORE, dollars=round(v, 2)) for s, v in orders.items()]))
    return out


def main():
    state = json.load(open(pl.STATE))
    client = make_client()
    data, trade = DataClient(client), TradeClient(client)
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")] + pl.EXTRA
    others = [s for s in symbols if s not in pl.CORE]
    slots = list(pl.SLOTS)
    names_of = {s: pl.ROTATE.get(s, [s]) for s in slots}
    slot_names = [t for s in slots for t in names_of[s]]

    bars = pl.fresh_bars(data, symbols + slot_names)
    last_bar = bars["close"].dropna(how="all").index[-1]
    day = pd.Timestamp(sys.argv[1]) if len(sys.argv) > 1 else pd.bdate_range(last_bar + pd.Timedelta(days=1), periods=1)[0]
    for f in bars:
        bars[f].loc[day] = np.nan
    panels = build_panels(symbols, bars={f: bars[f][symbols] for f in bars})
    slot_close = bars["close"][slot_names]

    account = trade.account_v2.get_account_list().json()[0]["account_id"]
    cur = {c["currency"]: c for c in trade.account_v2.get_account_balance(account).json().get("account_currency_assets", [])}
    rate = state["yen_per_dollar"]
    cash = float(cur.get("USD", {}).get("cash_balance", 0)) + float(cur.get("JPY", {}).get("cash_balance", 0)) / rate
    positions = trade.account_v2.get_account_position(account).json() or []
    shares = pd.Series(0.0, index=symbols)
    held = {}
    for pos in positions:
        held[pos["symbol"]] = float(pos.get("market_value") or 0)
        if pos["symbol"] in shares.index:
            shares[pos["symbol"]] = float(pos.get("quantity", pos.get("qty", 0)) or 0)
    done, days = len(state["done_days"]), state["days"]
    days_left = days - done
    plain_daily = min((cash + sum(held.values())) / days, pl.DAILY_CAP_YEN / 2 / rate)
    pots = pl.settle_pots(state.get("pots"), slots, cash)
    cfg = pl.LIVE

    # The next session, as plan_live.py would decide it.
    orders = decide(day, pots["security"], shares, days_left, plain_daily * pl.SECURITY_SHARE, panels, pl.CORE, others, cfg)
    real = [dict(pot="security", name=s, dollars=round(v, 2)) for s, v in orders.items()]
    wait = (slot_close / slot_close.shift(5) - 1).shift(1).loc[day] >= CFG["jump"]
    for s in slots:
        if s in pl.HOLD:
            continue
        turn = done % len(names_of[s])
        free = [n for n in names_of[s][turn:] + names_of[s][:turn] if not wait[n]]
        if free and pots[s] / days_left >= CFG["min_order"]:
            real.append(dict(pot=s, name=free[0], dollars=round(pots[s] / days_left, 2)))
    floor = pl.DAILY_FLOOR_YEN / rate                           # the owner's floor for the day: the slots that buy cover the difference
    alone = sum(o["dollars"] for o in real)
    raised = pl.cover({o["name"]: o["dollars"] for o in real}, {o["name"]: o["pot"] for o in real if o["pot"] != "security"}, pots, floor)
    base = {o["name"]: o["dollars"] for o in real}               # before the floor, for the look ahead below
    for o in real:
        o["dollars"] = round(o["dollars"] + raised.get(o["name"], 0.0), 2)
    four = states(pots["security"], days_left, plain_daily * pl.SECURITY_SHARE, held)
    ordinary = [dict(pot="security", name=p["name"], dollars=p["dollars"]) for p in four[1]["parts"]]
    ordinary += [dict(pot=s, name=names_of[s][done % len(names_of[s])], dollars=round(pots[s] / days_left, 2)) for s in slots]
    blocked = panels["above_band"].loc[day].fillna(False) | (panels["jump"].loc[day] >= CFG["jump"])
    rich = int((panels["rank"].loc[day] >= CFG["rich"]).sum())

    # The slots that take turns, day by day, with prices standing still.
    ahead_days = pd.bdate_range(day, periods=days_left)
    flat = slot_close.dropna(how="all").copy()
    for d in ahead_days:
        flat.loc[d] = flat.iloc[-1]
    waits = ((flat / flat.shift(5) - 1) >= CFG["jump"]).shift(1).loc[ahead_days]
    calendar = []
    for s in slots:
        if len(names_of[s]) < 2:
            continue
        picks = []
        for k, d in enumerate(ahead_days):
            turn = (done + k) % len(names_of[s])
            free = [n for n in names_of[s][turn:] + names_of[s][:turn] if not waits.loc[d, n]]
            picks.append(dict(day=d.strftime("%m/%d"), name=None if s in pl.HOLD else (free[0] if free else None),
                              waiting=[n for n in names_of[s] if waits.loc[d, n]]))
        calendar.append(dict(pot=s, label=LABEL[s], names=names_of[s], hold=s in pl.HOLD, per_day=round(pots[s] / days_left, 2), days=picks))

    # The last day of the plan if every morning looked like the next one: security buys the same names in the same
    # proportions at that morning's pace, the slots follow their turns, and the floor is kept as on a real day.
    # While nothing in security can be bought, the half-pace buy goes each day to the core name held least by then
    # (pl.FALLBACK_TIE: with prices standing still the two ranks stay level).
    now_state = "none" if all(blocked[s] for s in pl.CORE) and not any(o["name"] not in pl.CORE for o in real if o["pot"] == "security") else "other"
    bought, left = {}, dict(pots)
    security = {o["name"]: base[o["name"]] for o in real if o["pot"] == "security"}
    pace = sum(security.values()) / (pots["security"] / days_left)
    turns = {c["pot"]: c["days"] for c in calendar}
    for k, d in enumerate(ahead_days):
        remaining = days_left - k
        budget = min(left["security"] / remaining * pace, 2 * plain_daily * pl.SECURITY_SHARE, left["security"])
        if now_state == "none" and security:
            today = {min(pl.CORE, key=lambda n: held.get(n, 0.0) + bought.get(n, 0.0)): budget}
        else:
            today = {n: budget * v / sum(security.values()) for n, v in security.items()} if security else {}
        paying = {}
        for s in slots:
            name = turns[s][k]["name"] if s in turns else (None if s in pl.HOLD or waits.loc[d, s] else s)
            if name and left[s] / remaining >= CFG["min_order"]:
                today[name], paying[name] = left[s] / remaining, s
        for n, v in pl.cover(today, paying, left, floor).items():
            today[n] += v
        for n, v in today.items():
            bought[n] = bought.get(n, 0.0) + v
            left[paying.get(n, "security")] -= v

    pot_of = {n: s for s in slots for n in names_of[s]}
    group = lambda n: pot_of.get(n, "security")
    names = sorted(set(held) | set(bought), key=lambda n: -(held.get(n, 0) + bought.get(n, 0)))
    out = dict(
        as_of=str(last_bar.date()), next_day=str(day.date()), day_no=done + 1, days=days, days_left=days_left, rate=rate,
        cash=round(cash, 2), holdings=round(sum(held.values()), 2), plain_daily=round(plain_daily, 2), cap_yen=pl.DAILY_CAP_YEN,
        cfg=dict(core_share=CFG["core_share"], core_share_rich=CFG["core_share_rich"], max_others=CFG["max_others"], cheap=CFG["cheap"], rich=CFG["rich"],
                 very_rich=CFG["very_rich"], jump=CFG["jump"], heat=CFG["heat"], min_order=CFG["min_order"], min_sale=pl.MIN_SALE, step_yen=pl.STEP_YEN, max_orders=CFG["max_orders"], cap_other=round(pl.CAP_OTHER, 4),
                 day_cap=round(2 * plain_daily * pl.SECURITY_SHARE, 2), prefer=pl.PREFER, core=pl.CORE),
        design=[dict(pot="security", label=LABEL["security"], share=pl.SECURITY_SHARE, names=pl.CORE, others=len(others), hold=False)]
               + [dict(pot=s, label=LABEL[s], share=round((1 - pl.SECURITY_SHARE) / len(slots), 4), names=names_of[s], hold=s in pl.HOLD) for s in slots],
        pots=[dict(pot=k, label=LABEL[k], cash=round(v, 2), per_day=round(v / days_left, 2)) for k, v in pots.items()],
        states=four, now_state=now_state,
        blocked=int(blocked.sum()), watched=len(symbols), rich=rich,
        next=dict(real=real, ordinary=ordinary, real_total=round(alone + sum(raised.values()), 2), ordinary_total=round(sum(o["dollars"] for o in ordinary), 2),
                  floor=round(floor, 2), floor_yen=pl.DAILY_FLOOR_YEN, alone_total=round(alone, 2), raised={n: round(v, 2) for n, v in raised.items()}),
        calendar=calendar,
        now=[dict(name=n, pot=group(n), core=n in pl.CORE, value=round(held.get(n, 0.0), 2)) for n in names if held.get(n, 0) > 0],
        ahead=dict(last_day=ahead_days[-1].strftime("%m/%d"),
                   names=[dict(name=n, pot=group(n), core=n in pl.CORE, now=round(held.get(n, 0.0), 2), add=round(bought.get(n, 0.0), 2)) for n in names],
                   cash=[dict(pot=k, label=LABEL[k], left=round(max(v, 0.0), 2)) for k, v in left.items()]),
    )
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    if os.path.exists(PAGE):
        page = open(PAGE).read()
        block = "/*data*/" + json.dumps(out, ensure_ascii=False).replace("</", "<\\/") + "/*enddata*/"
        page, n = re.subn(r"/\*data\*/.*?/\*enddata\*/", lambda m: block, page, flags=re.S)
        open(PAGE, "w").write(page)
        print("page filled:", n)
    pd.set_option("display.width", 200)
    print(json.dumps({k: out[k] for k in ("as_of", "next_day", "day_no", "days_left", "cash", "holdings", "plain_daily", "pots", "blocked", "watched", "rich", "now_state")}, ensure_ascii=False))
    for s in four:
        print(s["key"], s["total"], s["parts"])
    print("next real", out["next"]["real_total"], out["next"]["real"])
    print("next ordinary", out["next"]["ordinary_total"], out["next"]["ordinary"])
    for c in calendar:
        print(c["pot"], c["per_day"], "hold" if c["hold"] else "", [(d["day"], d["name"], ",".join(d["waiting"])) for d in c["days"]])
    print("ahead", out["ahead"])


if __name__ == "__main__":
    main()
