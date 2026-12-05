"""The five names outside the plan that the post-quantum research turned up, on the axes asked for before adding any:
how much expectation is already in the price, who is trading them (large orders), and how the business is growing.
The balance sheets are in pqc_value.py (cache/pqc_candidates.json); this prints them beside the rest.

  expectation  P/S against the name's own two years (rank), the close against the +1 sigma band, the 5- and 20-day
               moves, the distance from the 300-day high, the price over the last four quarters' earnings per share
               (Webull's forecast table gives earnings as reported, before adjustments, for both actuals and
               estimates, so amortisation after an acquisition shrinks them: LSCC), and the next quarter's
               estimate against a year earlier
  large orders dollars in large orders as a share of all dollars traded over the last five days (Webull's order-flow
               table gives five days at most), whether large orders bought more than they sold (lean), the same for
               small orders, and the median of the plan's 22 security names over the same days (from D1)
  growth       revenue of each of the last five quarters against a year earlier, the last twelve months against the
               twelve before, and the operating margin of the last twelve months and of the latest quarter

Usage: python draft/pqc_add.py
"""
import json
import os

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from d1_sync import run
from universe import UNIVERSE

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["RMBS", "STM", "LSCC", "MCHP", "NXPI"]
SECURITY = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
SIZES = ["large_in", "large_out", "medium_in", "medium_out", "small_in", "small_out"]


def flow_shares(t):
    """Large and small orders as shares of the dollars traded, and which way each leaned, over the rows given."""
    s = t[SIZES].astype(float).sum()
    whole = s.sum()
    return dict(large=(s.large_in + s.large_out) / whole * 100, large_lean=(s.large_in - s.large_out) / (s.large_in + s.large_out) * 100,
                small=(s.small_in + s.small_out) / whole * 100, small_lean=(s.small_in - s.small_out) / (s.small_in + s.small_out) * 100,
                all_lean=(s.large_in + s.medium_in + s.small_in - s.large_out - s.medium_out - s.small_out) / whole * 100, dollars=whole / 1e6)


def main():
    data = DataClient(make_client())
    page = {r["symbol"]: r for r in json.load(open(os.path.join(HERE, "cache", "pqc_candidates.json")))["rows"]}
    rows, quarters, days = [], {}, set()
    for sym in NAMES:
        p = page[sym]
        row = dict(symbol=sym, close=p["close"], rank=p["rank"], ps=p["ps"], ps_mid=p["ps_mid"], over_band=p["over_band"], d5=p["d5"], d20=p["d20"],
                   off_high=p["off_high"], x_after=p["x_after"], bs=p["bs"], net=p["net"], fcf_pct=p["fcf_pct"], debt_years=p["debt_years"],
                   equity_pct=p["equity_pct"], goodwill_pct=p["goodwill_pct"])

        flow = pd.DataFrame(data.fundamentals.get_capital_flow(sym, count=5).json() or [])
        days |= set(flow.date)
        row.update({"flow_" + k: v for k, v in flow_shares(flow).items()})
        last = flow_shares(flow[flow.date == flow.date.max()])
        row.update(flow_last_large=last["large"], flow_last_lean=last["large_lean"])

        eps = pd.DataFrame(data.fundamentals.get_forecast_eps(sym).json() or [])
        done, ahead = eps[eps.reported], eps[~eps.reported]
        actual, est = done.actual.astype(float), done.est.astype(float)
        row.update(pe=p["close"] / actual.iloc[-4:].sum() if len(actual) >= 4 and actual.iloc[-4:].sum() > 0 else np.nan,
                   beats=int((actual > est).sum()), reported=len(done), surprise=((actual / est - 1) * 100).mean())
        if len(ahead) and len(done):
            nxt = ahead.iloc[0]
            year_ago = done[(done.fiscal_year == nxt.fiscal_year - 1) & (done.fiscal_period == nxt.fiscal_period)]
            row.update(next_q=f"FY{int(nxt.fiscal_year)}Q{int(nxt.fiscal_period)}", next_est=float(nxt.est),
                       next_vs_last=(float(nxt.est) / actual.iloc[-1] - 1) * 100,
                       next_vs_year=(float(nxt.est) / float(year_ago.actual.iloc[0]) - 1) * 100 if len(year_ago) and float(year_ago.actual.iloc[0]) > 0 else np.nan)

        inc = pd.DataFrame(data.fundamentals.get_financials_income(sym, type="QUARTERLY", count=12).json())
        inc = inc.assign(end=pd.to_datetime(inc.end_date)).sort_values("end").reset_index(drop=True)
        rev, op = pd.to_numeric(inc.total_revenue, errors="coerce"), pd.to_numeric(inc.op_income, errors="coerce")
        yoy = (rev / rev.shift(4) - 1) * 100
        quarters[sym] = pd.Series(yoy.values, index=inc.end.dt.strftime("%Y-%m")).iloc[-5:]
        row.update(q_end=str(inc.end.iloc[-1].date()), q_yoy=yoy.iloc[-1], q_prev_yoy=yoy.iloc[-2], ttm_growth=(rev.iloc[-4:].sum() / rev.iloc[-8:-4].sum() - 1) * 100,
                   margin_ttm=op.iloc[-4:].sum() / rev.iloc[-4:].sum() * 100, margin_q=op.iloc[-1] / rev.iloc[-1] * 100,
                   margin_year_ago=op.iloc[-5] / rev.iloc[-5] * 100)
        rows.append(row)
    t = pd.DataFrame(rows).set_index("symbol")

    # The plan's security names over the same days, for a sense of what is usual.
    dates = sorted(f"{d[:4]}-{d[4:6]}-{d[6:]}" if "-" not in d else d for d in days)
    listed = ", ".join(f"'{d}'" for d in dates + [d.replace("-", "") for d in dates])
    stored = pd.DataFrame(run(f"SELECT symbol, date, {', '.join(SIZES)} FROM capital_flow WHERE date IN ({listed})")["results"])
    usual = pd.DataFrame({s: flow_shares(g) for s, g in stored[stored.symbol.isin(SECURITY)].groupby("symbol")}).T if len(stored) else pd.DataFrame()

    pd.set_option("display.width", 250, "display.max_columns", 40, "display.float_format", "{:.1f}".format)
    print("balance sheet (pqc_value.py)")
    print(t[["bs", "net", "fcf_pct", "debt_years", "equity_pct", "goodwill_pct"]].to_string())
    print("\nexpectation in the price")
    print(t[["close", "rank", "ps", "ps_mid", "over_band", "d5", "d20", "off_high", "pe", "beats", "reported", "surprise", "next_q", "next_est", "next_vs_last", "next_vs_year", "x_after"]].to_string())
    print(f"\nlarge orders, {dates[0]} to {dates[-1]} (dollars in millions; lean: + bought more than sold)")
    print(t[["flow_large", "flow_large_lean", "flow_small", "flow_small_lean", "flow_all_lean", "flow_dollars", "flow_last_large", "flow_last_lean"]].to_string())
    if len(usual):
        print(f"the plan's {len(usual)} security names over the same days, median: large {usual.large.median():.1f}%, large lean {usual.large_lean.median():+.1f}%, "
              f"small {usual.small.median():.1f}%, small lean {usual.small_lean.median():+.1f}%; large share from {usual.large.min():.1f}% to {usual.large.max():.1f}%")
    print("\ngrowth: revenue against a year earlier, by quarter end")
    print(pd.DataFrame(quarters).T.to_string())
    print(t[["q_end", "q_yoy", "q_prev_yoy", "ttm_growth", "margin_ttm", "margin_q", "margin_year_ago"]].to_string())
    t.to_csv(os.path.join(HERE, "cache", "pqc_add.csv"))


if __name__ == "__main__":
    main()
