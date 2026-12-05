"""How to weight the three names of the post-quantum parts slot (RMBS, STM, LSCC): numbers to choose by.

  risk      daily volatility over 60 and 250 days, the worst day and the deepest fall of the last 250 days, how the
            three move together and with what the plan already holds (QLYS) and the indexes (QQQ, SOXX)
  weights   equal turns, weights the other way round from volatility, and two by judgement (5:3:2 and 4:4:2)
  the past  every 10-day stretch of the bars at hand (about two years): the slot's cash spent a tenth a day on the
            name whose turn it is, the turn passing on when a name waits; value 60 trading days after the last buy.
            Two ways of waiting: after a 15% jump in five days (what slots do today), and also above the +1 sigma band
  next      who would be bought on each of the next days if prices stood still

Usage: python draft/pqc_weights.py
"""
import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from plan_live import fresh_bars
from plan_strategy import CFG

NAMES = ["RMBS", "STM", "LSCC"]
OTHERS = ["QLYS", "QQQ", "SOXX"]
DAYS, AFTER = 10, 60
PATTERNS = {                                   # ten turns each; the share of turns is the weight
    "equal": ["RMBS", "STM", "LSCC"],
    "5:3:2": ["RMBS", "STM", "RMBS", "LSCC", "RMBS", "STM", "RMBS", "LSCC", "STM", "RMBS"],
    "4:4:2": ["RMBS", "STM", "LSCC", "RMBS", "STM", "RMBS", "STM", "LSCC", "RMBS", "STM"],
    "RMBS, STM only": ["RMBS", "STM"],
}


def waits(close, with_band):
    """Per day and name: does the name wait, judged on what was known at the previous close."""
    jump = close / close.shift(5) - 1 >= CFG["jump"]
    above = close > close.rolling(20).mean() + close.rolling(20).std()
    return (jump | above if with_band else jump).shift(1).fillna(True)


def run(close, wait, pattern, start, pot=100.0):
    """Spend the pot over DAYS from position `start`; return value AFTER days later per 100 spent, unspent cash, dollars by name."""
    held, spent = pd.Series(0.0, index=NAMES), pd.Series(0.0, index=NAMES)
    for k in range(DAYS):
        i = start + k
        turn = k % len(pattern)
        order = [n for n in pattern[turn:] + pattern[:turn] if not wait.iloc[i][n]]
        amount = pot / (DAYS - k)
        if order:
            held[order[0]] += amount / close.iloc[i][order[0]]
            spent[order[0]] += amount
            pot -= amount
    end = close.iloc[start + DAYS - 1 + AFTER]
    return (held * end).sum() + pot, pot, spent


def main():
    data = DataClient(make_client())
    close = fresh_bars(data, NAMES + OTHERS, count=600)["close"].dropna()
    ret = close.pct_change()
    pd.set_option("display.width", 220, "display.float_format", "{:.2f}".format)

    last = ret.iloc[-250:]
    fall = (close.iloc[-250:] / close.iloc[-250:].cummax() - 1).min() * 100
    risk = pd.DataFrame({"vol60": ret.iloc[-60:].std() * 100, "vol250": last.std() * 100, "worst_day": last.min() * 100, "deepest_fall": fall})
    print(f"risk, daily %, to {close.index[-1].date()}")
    print(risk.to_string())
    print("\nmoving together over 250 days (correlation of daily moves)")
    print(last.corr().loc[NAMES, NAMES + OTHERS].to_string())
    inv = 1 / risk.loc[NAMES, "vol250"]
    print("\nweights the other way round from 250-day volatility: " + ", ".join(f"{n} {w * 100:.0f}%" for n, w in (inv / inv.sum()).items()))

    three = close[NAMES]
    starts = range(25, len(three) - DAYS - AFTER)
    rows = []
    for with_band in (False, True):
        wait = waits(three, with_band)
        for label, pattern in PATTERNS.items():
            out = [run(three, wait, pattern, s) for s in starts]
            value = np.array([o[0] for o in out]) - 100
            spent = sum(o[2] for o in out)
            rows.append(dict(waits="jump or band" if with_band else "jump", weights=label, mean=value.mean(), low10=np.percentile(value, 10), worst=value.min(),
                             unspent=np.mean([o[1] for o in out]), **{n: spent[n] / spent.sum() * 100 for n in NAMES}))
    print(f"\nthe past: {len(starts)} stretches of {DAYS} days from {three.index[25].date()}, value {AFTER} days after the last buy, % of the pot")
    print(pd.DataFrame(rows).to_string(index=False))

    # The days ahead with prices standing still: add flat rows and see who waits.
    ahead = pd.bdate_range(three.index[-1] + pd.Timedelta(days=1), periods=DAYS)
    flat = pd.concat([three, pd.DataFrame([three.iloc[-1]] * DAYS, index=ahead)])
    print("\nnext days if prices stood still (who waits; who is bought under each weighting)")
    for with_band in (False, True):
        wait = waits(flat, with_band).loc[ahead]
        table = pd.DataFrame(index=[d.strftime("%m-%d") for d in ahead])
        table["waiting"] = [", ".join(n for n in NAMES if wait.loc[d, n]) or "-" for d in ahead]
        for label, pattern in PATTERNS.items():
            picks = []
            for k, d in enumerate(ahead):
                turn = k % len(pattern)
                order = [n for n in pattern[turn:] + pattern[:turn] if not wait.loc[d, n]]
                picks.append(order[0] if order else "-")
            table[label] = picks
        print("waits after a jump" + (" or above the band" if with_band else ""))
        print(table.to_string())
        print("  turns: " + "; ".join(f"{label}: " + ", ".join(f"{n} {int((table[label] == n).sum())}" for n in NAMES) for label in PATTERNS))


if __name__ == "__main__":
    main()
