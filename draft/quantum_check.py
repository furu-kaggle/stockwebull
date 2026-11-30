"""Would quantum stocks do for the two open slots (20% of the plan)?

Five tables:
  1. how each name has moved: yearly swing, how it moves with the core and the Nasdaq, the last year, and four sell-offs
  2. the whole plan (50% core, NOC/MCD/PEP 10% each) with the last 20% in each alternative
  3. how much of that growth came from the one boom (2024-10..2025-10), and whose moves make the plan swing
  4. whether Webull Japan lets us buy each name, and in fractions
  5. the business behind each name: sales, operating loss, new shares issued, price against sales
With --x, also what X says (posts are added to x_lineup.csv; $QNT is skipped, a crypto token shares the tag).

Usage: python draft/quantum_check.py [--refresh] [--x]
"""
import sys
import time

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

import diversify_profile as dp
from _client import make_client
from long_history import prices

NAMES = ["IONQ", "RGTI", "QBTS", "QUBT", "QTUM", "QNT", "INFQ", "XNDU", "ARQQ", "LAES", "BTQ"]     # QTUM is the fund
BASKET = ["IONQ", "RGTI", "QBTS", "QUBT"]                                                            # the four with history since 2022
OTHERS = ["QLYS", "TENB", "NOC", "MCD", "PEP", "NEE", "GLD", "IEF", "KR", "QQQ", "SPY"]
FALLS = {"2021-11..2022-11": ("2021-11-09", "2022-11-03"), "tariffs 2025": ("2025-02-19", "2025-04-08"),
         "2025-07..2026-04": ("2025-07-09", "2026-04-10"), "AI rout 2026": ("2026-10-06", "2026-11-20")}


def moves(adj, names):
    ret = adj.pct_change()
    core = ret[["QLYS", "TENB"]].mean(axis=1)
    last, rows = adj.index[-1], {}
    for s in names + ["QQQ"]:
        a, r = adj[s].dropna(), ret[s].dropna()
        row = dict(first=a.index[0].date(), swing=r.iloc[-750:].std() * np.sqrt(252) * 100, with_core=r.iloc[-750:].corr(core.iloc[-750:]), with_qqq=r.iloc[-750:].corr(ret["QQQ"].iloc[-750:]),
                   ret_1y=(a.iloc[-1] / a.loc[a.index >= last - pd.DateOffset(years=1)].iloc[0] - 1) * 100, from_high=(a.iloc[-1] / a.iloc[-252:].max() - 1) * 100,
                   deepest=(a / a.cummax() - 1).min() * 100)
        for k, (x, y) in FALLS.items():
            w = a.loc[x:y]
            row[k] = (w.iloc[-1] / w.iloc[0] - 1) * 100 if len(w) > 5 and a.index[0] <= pd.Timestamp(x) + pd.Timedelta(days=5) else np.nan
        rows[s] = row
    return pd.DataFrame(rows).T


def whole(adj, start):
    """The plan with the last 20% in each alternative, rebalanced daily, from `start`."""
    ret = adj.pct_change()
    core, basket = ret[["QLYS", "TENB"]].mean(axis=1), ret[BASKET].mean(axis=1)
    base = 0.5 * core + 0.1 * ret[["NOC", "MCD", "PEP"]].sum(axis=1)
    last = {"now: NEE + GLD": 0.1 * ret["NEE"] + 0.1 * ret["GLD"], "IEF + KR": 0.1 * ret["IEF"] + 0.1 * ret["KR"], "QTUM 20%": 0.2 * ret["QTUM"],
            "four quantum names 20%": 0.2 * basket, "quantum 10% + IEF 10%": 0.1 * basket + 0.1 * ret["IEF"], "quantum 10% + NEE 10%": 0.1 * basket + 0.1 * ret["NEE"],
            "IONQ alone 10% + IEF 10%": 0.1 * ret["IONQ"] + 0.1 * ret["IEF"], "core 70% instead": 0.2 * core}
    out = {}
    for name, x in last.items():
        r = (base + x).loc[start:].dropna()
        if len(r) < 200:
            continue
        w = (1 + r).cumprod()
        row = dict(growth=(w.iloc[-1] ** (252 / len(r)) - 1) * 100, swing=r.std() * np.sqrt(252) * 100, deepest=(w / w.cummax() - 1).min() * 100)
        for k, (a, b) in FALLS.items():
            if pd.Timestamp(a) >= r.index[0]:
                row[k] = ((1 + r.loc[a:b]).prod() - 1) * 100
        out[name] = row
    return pd.DataFrame(out).T


def one_boom(adj, start="2022-04-01", boom=("2024-10-01", "2025-10-31")):
    """How much of the plan's growth with quantum came from the one boom, and who drives the daily swing."""
    ret = adj.pct_change()
    core, basket = ret[["QLYS", "TENB"]].mean(axis=1), ret[BASKET].mean(axis=1)
    rest = 0.1 * ret[["NOC", "MCD", "PEP"]].sum(axis=1)
    plans = {"now: NEE + GLD": {"core": 0.5 * core, "rest": rest + 0.1 * ret["NEE"] + 0.1 * ret["GLD"]},
             "four quantum names 20%": {"core": 0.5 * core, "quantum": 0.2 * basket, "rest": rest},
             "quantum 10% + IEF 10%": {"core": 0.5 * core, "quantum": 0.1 * basket, "rest": rest + 0.1 * ret["IEF"]}}
    rows = {}
    for name, parts in plans.items():
        r = sum(parts.values()).loc[start:].dropna()
        cut, late = r[(r.index < boom[0]) | (r.index > boom[1])], r.iloc[-750:]
        rows[name] = dict(growth=((1 + r).prod() ** (252 / len(r)) - 1) * 100, without_boom=((1 + cut).prod() ** (252 / len(cut)) - 1) * 100, in_boom=((1 + r.loc[boom[0]:boom[1]]).prod() - 1) * 100,
                          **{"swing_from_" + k: v.iloc[-750:].cov(late) / late.var() * 100 for k, v in parts.items()})
    held = {s: (adj[s].iloc[-1] / adj[s].loc[start:].iloc[0] - 1) * 100 for s in BASKET}
    return pd.DataFrame(rows).T, held


def buyable(data, names):
    rows = {}
    for s in names:
        try:
            found = [x for x in data.instrument.get_instrument(s, "US_STOCK").json() if x.get("symbol") == s]
            rows[s] = dict(status=found[0].get("status"), fractions=found[0].get("fractionable"), name=(found[0].get("name") or "")[:40]) if found else dict(status="none")
        except Exception as err:
            rows[s] = dict(status="error " + str(err).split("RequestID")[0][:40])
        time.sleep(0.25)
    return pd.DataFrame(rows).T


def business(data, names, close):
    """Last four quarters, in $ millions; `ps` is the company's value over its sales."""
    raw, rows = dp.pull(data, names), {}
    for s in names:
        inc = pd.DataFrame(raw[s].get("income") or [])
        if len(inc) < 4:
            continue
        inc = inc.sort_values("end_date")
        rev, op, net, sh = (pd.to_numeric(inc[c], errors="coerce") for c in ("total_revenue", "op_income", "net_income", "diluted_avg_shares"))
        value = close[s].dropna().iloc[-1] * sh.iloc[-1] / 1e6
        rows[s] = dict(quarters=len(inc), last=inc.end_date.iloc[-1], sales=rev.iloc[-4:].sum() / 1e6, sales_before=rev.iloc[-8:-4].sum() / 1e6 if len(inc) >= 8 else np.nan,
                       op_income=op.iloc[-4:].sum() / 1e6, net_income=net.iloc[-4:].sum() / 1e6, value=value, ps=value / (rev.iloc[-4:].sum() / 1e6),
                       new_shares_1y=(sh.iloc[-1] / sh.iloc[-5] - 1) * 100 if len(inc) >= 5 else np.nan)
        rating = raw[s].get("rating") or {}
        counts = [dp.number(rating.get(k)) for k in ("strong_buy", "buy", "hold", "under_perform", "sell")]
        if np.nansum(counts) > 0:
            rows[s].update(analysts=np.nansum(counts), buy_share=np.nansum(counts[:2]) / np.nansum(counts) * 100)
        target = dp.number((raw[s].get("target") or {}).get("mean"))
        if not np.isnan(target):
            rows[s].update(target_gap=(target / close[s].dropna().iloc[-1] - 1) * 100)
    return pd.DataFrame(rows).T


def on_x(names):
    from concurrent.futures import ThreadPoolExecutor
    import x_lineup as X
    months = pd.period_range("2026-05", pd.Timestamp.now().strftime("%Y-%m"), freq="M")
    with ThreadPoolExecutor(4) as pool:
        posts = [r for part in pool.map(lambda t: X.collect(t, months, 3), names) for r in part]
    old = pd.read_csv(X.OUT)
    pd.concat([old[~old.ticker.isin(names)], pd.DataFrame(posts).drop_duplicates(["ticker", "id"])]).to_csv(X.OUT, index=False)
    table, _ = X.summary()
    return table.loc[[n for n in names if n in table.index], ["before", "heat", "heat_likes", "posts", "tone", "buy", "sell", "rich_talk", "capped"]]


def main():
    pd.set_option("display.width", 250, "display.float_format", "{:+.1f}".format)
    got = []
    for s in NAMES:
        try:
            prices([s], refresh="--refresh" in sys.argv)
            got.append(s)
        except Exception:
            print("no prices:", s)
    p = prices(sorted(set(got + OTHERS)))
    adj = p["adj"].ffill()
    print(moves(adj, got).to_string())
    for start in ("2018-10-01", "2022-04-01"):
        print(f"\n50% core, NOC/MCD/PEP 10% each, and 20% in ... (since {start})")
        print(whole(adj, start).to_string())
    table, held = one_boom(adj)
    print("\nSince 2022-04: growth a year, the same leaving out 2024-10..2025-10, the gain inside it, and whose moves make the plan swing (%, last 750 days)")
    print(table.to_string())
    print("bought on 2022-04-01 and held:", {s: round(v) for s, v in held.items()})
    data = DataClient(make_client())
    print("\nAt Webull Japan (OC = can be bought)")
    print(buyable(data, NAMES).to_string())
    stocks = [s for s in got if s != "QTUM"]
    print("\nThe business, last four quarters ($ millions)")
    print(business(data, stocks, p["close"]).to_string())
    if "--x" in sys.argv:
        print("\nOn X")
        print(on_x([s for s in stocks if s != "QNT"]).to_string())


if __name__ == "__main__":
    main()
