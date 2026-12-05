"""Run the savings plan for today: work out the orders from fresh prices and, with --live, send them.

Without --live nothing is sent: the script prints what it would do (a dry run).
State (start date, plan length, yen-to-dollar assumption) lives in draft/plan_state.json.
Buys are market orders for a fractional quantity, which only fill in the regular session.

From 2026-11-30 the plan's cash is held in pots: one for security (the rules in plan_strategy decide where it
goes) and 10% for each other slot (one company or fund, or a few names bought one a day in turn). Every day each
pot spends its own cash divided by the days left. A security name that fails the band / jump check is not bought
(the money stays in the security pot); a slot is bought every day unless it jumped 15% in five days.

Usage: python draft/plan_live.py [--live] [--status]
"""
import argparse
import json
import os
import uuid
from datetime import date

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient
from webull.trade.trade_client import TradeClient

from _client import make_client
from plan_strategy import CFG, build_panels, decide
from universe import UNIVERSE

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "plan_state.json")
CORE = ["QLYS", "TENB"]
EXTRA = []                            # AXON was here from 2026-11-19 to 11-27; dropped as a place to move to (it fell 17-56% in every past sell-off)
PREFER = ["GEN", "FTNT"]              # where to go first when the core is rich (results improving, multiple still low)
# The owner's shape: half of the plan's cash for security and five other slots of 10% each (2026-11-28).
# On 2026-11-30, before the first order in this shape, the owner gave the gold slot to quantum stocks and left the
# power slot undecided; until it was decided its 10% stayed with security (60%).
# On 2026-12-05 the owner named the fifth slot: chip makers that sell post-quantum parts (RMBS, STM, LSCC, in equal
# turns; research/diversification.md, 追加20). Its pot was set by hand in plan_state.json to what the NOC, MCD and
# PEP pots had left ($27.59, the same $2.76 a day), taken out of the security pot; the owner chose that over the
# full tenth ($41.38) because these names move 4-6% a day and report no post-quantum sales yet.
# The cash is divided once into pots (state["pots"]); every day each pot spends its own cash / days left.
SECURITY_SHARE = 0.5
SLOTS = {"NOC": "defense", "MCD": "restaurants", "PEP": "drinks", "quantum": "quantum", "pqc": "post-quantum parts"}   # research/diversification.md, 追加8, 追加13 and 追加20
# A slot too small to split (about $2.8 a day against a $1 minimum order) buys one of its names a day, in turn.
# Four different ways of building the machine; sales growing at each. The quantum fund (QTUM) cannot be bought here.
# The three chip makers move together (0.7) and apart from QLYS (0.05); unequal turns changed nothing in two years
# of past plans (pqc_weights.py), so the turns are equal.
ROTATE = {"quantum": ["IONQ", "QNT", "RGTI", "INFQ"], "pqc": ["RMBS", "STM", "LSCC"]}
# Slots the owner has put on hold: nothing is bought and the cash stays in the pot until the entry is removed.
# quantum was on hold from 2026-12-02 (the four names had risen 20-30% in five days) to 2026-12-05, when the owner
# said to resume it. Its names still wait after a 15% jump in five days, like every slot name.
HOLD = {}
CAP_OTHER = 1 / 3                     # the largest share of the whole day that one security name outside the core may take
DAILY_CAP_YEN = 9000                  # twice the plain daily amount; raised from 3,300 when the period was cut to one month (2026-11-19)
# The owner, 2026-12-05: keep the day at about 4,300 yen (100,000 yen over 23 days). When security cannot take its
# half, the other half covers the difference, and the day shrinks only when the other half cannot cover it either.
# So on a day that comes out below this, the slots that buy that day buy more, each from its own pot (see cover()).
# A day the rules make larger than this is left as it is.
DAILY_FLOOR_YEN = 4300
# The owner, 2026-12-05: on a day when no security name can be bought, the one core name bought at half pace is the
# least stretched one, and core names within this many P/S-rank points of each other count as level: the one held
# least is bought. Before, a tie went to the first name in CORE every day (QLYS), which piled the plan into it.
FALLBACK_TIE = 5.0
# The owner, 2026-12-05: a sale goes out only when the holding is $10 or more above its target. Every sale costs an
# SEC fee of about one cent (1% of a $1 sale, 0.1% of a $10 sale); buys still start at $1.
MIN_SALE = 10.0
LIVE = dict(CFG, prefer=PREFER, cap_other=CAP_OTHER / SECURITY_SHARE, fallback_tie=FALLBACK_TIE, min_sale=MIN_SALE)     # the settings every look-ahead script shares


def fresh_bars(data, symbols, count=600):
    rows = []
    for i in range(0, len(symbols), 5):
        resp = data.market_data.get_batch_history_bar(symbols[i:i + 5], "US_STOCK", "D", count=str(count)).json()
        for item in resp["result"]:
            for b in item.get("result") or []:
                day = pd.Timestamp(b["time"]).tz_convert("America/New_York").normalize().tz_localize(None)
                rows.append((day, item["symbol"], float(b["open"]), float(b["close"])))
    long = pd.DataFrame(rows, columns=["date", "symbol", "open", "close"])
    return {f: long.pivot(index="date", columns="symbol", values=f)[symbols].sort_index() for f in ("open", "close")}


def latest_prices(data, symbols):
    """Latest regular-session trade price per symbol and the New York date it belongs to."""
    prices, days = {}, set()
    for i in range(0, len(symbols), 10):
        resp = data.market_data.get_batch_history_bar(symbols[i:i + 10], "US_STOCK", "M1", count="1").json()
        for item in resp["result"]:
            bars = item.get("result") or []
            if bars:
                prices[item["symbol"]] = float(bars[0]["close"])
                days.add(pd.Timestamp(bars[0]["time"]).tz_convert("America/New_York").date())
    return pd.Series(prices), days


def settle_pots(pots, slots, cash):
    """The plan's cash by pot, after any change of shape since the pots were last saved."""
    pots = dict(pots or {})
    each = (1 - SECURITY_SHARE) / len(slots)
    if not pots:                                               # first day of the shape: divide the cash
        pots = {"security": cash * SECURITY_SHARE, **{s: cash * each for s in slots}}
    pots.setdefault("security", 0.0)
    was = [k for k in pots if k != "security"]
    gone, came = [k for k in was if k not in slots], [s for s in slots if s not in was]
    for old_name, new_name in zip(gone, came):                 # a slot given to another name: the new name takes over that pot
        pots[new_name] = pots.pop(old_name)
    for old_name in gone[len(came):]:                          # a slot closed: its cash goes back to security
        pots["security"] += pots.pop(old_name)
    opened = came[len(gone):]                                  # a slot opened: carved out of the security pot, in proportion to the shares
    piece = pots["security"] * each / (SECURITY_SHARE + each * len(opened)) if opened else 0.0
    for new_name in opened:
        pots[new_name] = piece
        pots["security"] -= piece
    pots = {k: max(v, 0.0) for k, v in pots.items()}
    pots["security"] = max(pots["security"] + cash - sum(pots.values()), 0.0)     # fills land a few cents off the estimate; security absorbs the difference
    return pots


def cover(orders, pot_of, pots, floor):
    """Extra dollars for today's slot orders so that the day's buys reach `floor`.

    orders: today's {name: dollars}; pot_of: {slot name bought today: its pot}. The difference is split evenly over
    those names. A name stops at what its own pot holds and at CAP_OTHER of the floor (the same cap as a security
    name outside the core); what it cannot take is passed to the others, and what nobody can take is not spent.
    """
    short = floor - sum(v for v in orders.values() if v > 0)
    room = {n: max(min(pots[pot_of[n]], CAP_OTHER * floor) - orders[n], 0.0) for n in pot_of}
    extra = dict.fromkeys(pot_of, 0.0)
    takers = [n for n in pot_of if room[n] > 0]
    while short > 0.005 and takers:
        part = short / len(takers)
        for n in list(takers):
            add = min(part, room[n] - extra[n])
            extra[n] += add
            short -= add
            if room[n] - extra[n] <= 1e-9:
                takers.remove(n)
    return {n: v for n, v in extra.items() if v >= 0.01}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="send the orders (default: dry run)")
    parser.add_argument("--status", action="store_true", help="show today's orders, positions and cash, then stop")
    parser.add_argument("--anytime", action="store_true", help="allow --live outside the regular US session")
    args = parser.parse_args()
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"start": None, "days": 60, "yen_per_dollar": 155.0, "done_days": []}
    client = make_client()
    data, trade = DataClient(client), TradeClient(client)
    symbols = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")] + EXTRA
    others = [s for s in symbols if s not in CORE]
    slots = list(SLOTS)                                          # the pots besides security
    slot_names = [t for s in slots for t in ROTATE.get(s, [s])]   # what those pots may buy

    account = trade.account_v2.get_account_list().json()[0]["account_id"]
    now_et = pd.Timestamp.now(tz="America/New_York")
    today = now_et.normalize().tz_localize(None)                 # the US trading date
    in_session = now_et.weekday() < 5 and (9, 35) <= (now_et.hour, now_et.minute) < (15, 55)
    if args.status:
        show_status(trade, account)
        return
    if args.live and today.date().isoformat() in state["done_days"]:
        print(f"{today.date()}: orders were already sent today; nothing more is sent.")
        return
    if args.live and not in_session and not args.anytime:
        print(f"It is {now_et:%Y-%m-%d %H:%M} in New York: outside the regular session, so nothing is sent.")
        return

    bars = fresh_bars(data, symbols + slot_names)
    for f in bars:                                             # add a row for today so that "known at the previous close" lines up
        if bars[f].index[-1] < today:
            bars[f].loc[today] = np.nan
    panels = build_panels(symbols, bars={f: bars[f][symbols] for f in bars})
    slot_close = bars["close"][slot_names]
    # A slot is bought every day; it waits only after a 15% jump in five days. Waiting whenever the price is above
    # its band was tried on 13 years of these names: a third of the plans ended with money unspent (15% of the pot
    # on average) and the result was worse than buying every day (+2.84% against +3.25% sixty days after the plan).
    slot_wait = (slot_close / slot_close.shift(5) - 1).shift(1).loc[today] >= CFG["jump"]

    balance = trade.account_v2.get_account_balance(account).json()
    cur = {c["currency"]: c for c in balance.get("account_currency_assets", [])}
    rate = state["yen_per_dollar"]
    cash = float(cur.get("USD", {}).get("cash_balance", 0)) + float(cur.get("JPY", {}).get("cash_balance", 0)) / rate
    positions = trade.account_v2.get_account_position(account).json() or []
    shares = pd.Series(0.0, index=symbols)
    for pos in positions:
        if pos.get("symbol") in shares.index:
            shares[pos["symbol"]] = float(pos.get("quantity", pos.get("qty", 0)) or 0)

    days_left = state["days"] - len(state["done_days"])
    held = sum(float(pos.get("market_value") or 0) for pos in positions)       # everything the plan has bought, slots and earlier names included
    plain_daily = min((cash + held) / state["days"], DAILY_CAP_YEN / 2 / rate)
    pots = settle_pots(state.get("pots"), slots, cash)
    orders = decide(today, pots["security"], shares, days_left, plain_daily * SECURITY_SHARE, panels, CORE, others, LIVE)
    pot_of = {}                                                # which pot pays for each slot order
    for s in slots:                                            # a name that jumped waits; its pot catches up on later days
        if s in HOLD:
            continue
        turn = len(state["done_days"]) % len(ROTATE.get(s, [s]))
        names = [n for n in ROTATE.get(s, [s])[turn:] + ROTATE.get(s, [s])[:turn] if not slot_wait[n] and pd.notna(slot_close[n].shift(1).loc[today])]
        amount = min(pots[s] / max(days_left, 1), pots[s])
        if names and amount >= CFG["min_order"]:
            orders[names[0]] = amount
            pot_of[names[0]] = s
    floor = DAILY_FLOOR_YEN / rate
    before = sum(v for v in orders.values() if v > 0)
    raised = cover(orders, pot_of, pots, floor)                # the other half covers what security could not take
    for name, dollars in raised.items():
        orders[name] += dollars
    if today.date().isoformat() in state.get("max_days", []):     # days the owner asked to buy up to the daily cap
        buys = sum(v for v in orders.values() if v > 0)
        target = min(2 * plain_daily, cash)
        if 0 < buys < target:
            orders = {s: (v * target / buys if v > 0 else v) for s, v in orders.items()}

    # Size orders with the price trading right now; if the market has not traded today, it is closed.
    now_px, traded_days = latest_prices(data, CORE + [s for s in orders if s not in CORE])
    if args.live and today.date() not in traded_days:
        print(f"No trades today ({today.date()}) in {', '.join(CORE)}: the market looks closed, so nothing is sent.")
        return
    last = now_px.reindex(symbols + slot_names).fillna(pd.concat([panels["prev_close"].loc[today], slot_close.shift(1).loc[today]]))
    print(f"{today.date()}  day {len(state['done_days']) + 1} of {state['days']}   cash ${cash:,.2f} (yen at {rate:.0f}/$)   plain daily ${plain_daily:.2f}"
          f"   prices as of {bars['close'].dropna(how='all').index[-1].date()}")
    view = pd.DataFrame({"P/S rank": panels["rank"].loc[today], "BB50 sigma": panels["z50"].loc[today], "above BB20+1s": panels["above_band"].loc[today],
                         "5d move%": panels["jump"].loc[today] * 100, "quality ok": panels["quality"].loc[today]})
    pd.set_option("display.width", 200, "display.float_format", "{:.1f}".format)
    print(view.loc[CORE + [s for s in orders if s not in CORE and s not in pot_of]].to_string())
    print("pots: " + ", ".join(f"{k} ${v:.2f}" for k, v in pots.items()) + ";  slot names waiting today: " + (", ".join(s for s in slot_names if slot_wait[s]) or "none") + (";  on hold: " + ", ".join(HOLD) if HOLD else ""))
    if raised or before < floor - 0.005:
        after = sum(v for v in orders.values() if v > 0)
        print(f"floor of {DAILY_FLOOR_YEN:,} yen a day (${floor:.2f}, the owner's rule of 2026-12-05): the rules alone gave ${before:.2f}; "
              + (", ".join(f"{n} +${v:.2f}" for n, v in raised.items()) + " from their own pots" if raised else "no slot could take more")
              + (f"; ${floor - after:.2f} could not be covered, so the day is smaller" if after < floor - 0.005 else ""))
    total, sent, failed = 0.0, [], []
    for sym, amount in sorted(orders.items(), key=lambda kv: kv[1]):      # sells first
        side = "BUY" if amount > 0 else "SELL"
        qty = round(abs(amount) / last[sym], 5)
        if side == "SELL":
            qty = min(qty, round(float(shares[sym]), 5))
        total += amount
        print(f"  {side} {sym}  ${abs(amount):.2f}  ~{qty} shares at about ${last[sym]:.2f}" + (f"   [{pot_of[sym]} slot]" if pot_of.get(sym, sym) != sym else ""))
        if args.live and qty > 0:
            order = {"client_order_id": uuid.uuid4().hex, "symbol": sym, "instrument_type": "EQUITY", "market": "US", "side": side,
                     "order_type": "MARKET", "entrust_type": "QTY", "quantity": f"{qty:.5f}", "time_in_force": "DAY",
                     "support_trading_session": "N", "account_tax_type": "SPECIFIC"}
            try:
                resp = trade.order_v3.place_order(account, [order])
                print("    sent:", resp.status_code, json.dumps(resp.json(), ensure_ascii=False)[:200])
                sent.append({"symbol": sym, "side": side, "qty": qty, "client_order_id": order["client_order_id"]})
                pots[pot_of.get(sym, "security")] += (-1 if side == "BUY" else 1) * qty * last[sym]
            except Exception as err:                              # one refusal must not stop the other orders
                print("    REFUSED:", str(err).split("RequestID")[0][:240])
                failed.append(sym)
    print(f"  total ${total:.2f} (about {total * rate:,.0f} yen)" + ("" if args.live else "   [dry run: nothing sent]"))
    if args.live:
        print(f"  sent {len(sent)}, refused {len(failed)}" + (f" ({', '.join(failed)})" if failed else ""))
        if sent:                                                  # a day counts only if something actually went out
            state["start"] = state["start"] or today.date().isoformat()
            state["done_days"].append(today.date().isoformat())
            state.setdefault("orders", {})[today.date().isoformat()] = sent
            state["pots"] = {k: round(v, 4) for k, v in pots.items()}
            json.dump(state, open(STATE, "w"), indent=1)


def show_status(trade, account):
    balance = trade.account_v2.get_account_balance(account).json()
    for c in balance.get("account_currency_assets", []):
        print(f"  {c['currency']}: cash {c['cash_balance']}  market value {c['market_value']}  buying power {c['buying_power']}")
    positions = trade.account_v2.get_account_position(account).json() or []
    print(f"  positions: {len(positions)}")
    for pos in positions:
        print("   ", {k: pos.get(k) for k in ("symbol", "quantity", "cost_price", "last_price", "market_value", "unrealized_profit_loss") if k in pos} or pos)
    for label, fn in (("open orders", lambda: trade.order_v3.list_order_open(account)), ("order history", lambda: trade.order_v3.list_order_history(account))):
        try:
            body = fn().json()
            items = body.get("orders", body.get("data", body)) if isinstance(body, dict) else body
            print(f"  {label}: {len(items) if hasattr(items, '__len__') else '?'}")
            for item in (items or [])[:12]:
                order = (item.get("orders") or [item])[0] if isinstance(item, dict) else item
                print("   ", {k: order.get(k) for k in ("symbol", "side", "status", "order_type", "total_quantity", "filled_quantity", "filled_price", "place_time_at") if k in order} or str(order)[:200])
        except Exception as err:
            print(f"  {label}: could not be read ({str(err).split('RequestID')[0][:120]})")


if __name__ == "__main__":
    main()
