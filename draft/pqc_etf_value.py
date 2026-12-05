"""How much of the post-quantum migration could the security names take, and is that already in the price?

Facts, straight from the API (the plan's caches are not touched), for the plan's 22 security names at two closes:
  cap        close x shares outstanding (latest balance sheet), in billions of dollars
  sales      sales of the last four quarters; growth on the year before; margin, operating profit / sales
  ps, rank   price-to-sales and its rank within the name's own two years (100 = dearest; the plan's own measure)
and the closes of the three security ETFs on the same two days.

The estimate takes the Fermi numbers of research/diversification.md (追加28) and the assumptions in ASSUME below:
  share      the part of the migration's sales that the 22 names take; the base rate is their part of world security spending today
  value      low: ten years of that sales at an after-tax margin, discounted; high: the same sales valued like the sales they already have
and sets it beside the market value the 22 names added between the two closes.

It also asks what price-to-sales the group's own sales and profit can carry (CARRY below), next to its PER, PBR and
price to free cash flow.

Writes cache/pqc_etf_value.json ({facts, names, estimate, level}) and prints the tables.
Usage: python draft/pqc_etf_value.py [2026-12-01] [2026-12-04]
"""
import json
import os
import sys

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from indicator_compare import as_of, trailing_rank
from universe import UNIVERSE

HERE = os.path.dirname(os.path.abspath(__file__))
BEFORE = sys.argv[1] if len(sys.argv) > 1 else "2026-12-01"
AFTER = sys.argv[2] if len(sys.argv) > 2 else "2026-12-04"
NAMES = [u[0] for u in UNIVERSE if u[1] == "security" and u[2] in ("pure", "mixed")]
ETFS = ["CIBR", "HACK", "BUG"]
BN = 1e9

# Facts from outside the API (sources in research/diversification.md, 追加28 and 追加29), in billions of dollars a year.
SECURITY_SPEND = 244.0            # world information-security spending in 2026 (Gartner)
PQC_MARKET_2026, PQC_MARKET_2031 = 0.60, 3.80   # the post-quantum market (MarketsandMarkets)

# Assumptions of the estimate. Every number here is a guess, not a published figure.
ASSUME = dict(
    sales_lo=6.0, sales_hi=12.0,   # the part of the migration that becomes somebody's sales, a year (追加28: 3-4 tenths of 200-300 over ten years)
    years=10,                      # how long the migration lasts
    share_cases=(0.5, 1.0, 2.0),   # the 22 names take half, the same, or double their part of security spending today
    margin=0.25,                   # after-tax profit on the added sales
    discount=0.10,                 # a year
)

# What price-to-sales can the group's own sales and profit carry? Each case: growth of sales fades in a straight line from the
# growth of today to `end_growth` over `years`, after `hold` years at today's rate; the after-tax margin climbs from today's
# operating margin to `end_margin`; profits are discounted at `discount`, and after `years` they grow at `end_growth` for ever.
CARRY = dict(years=10, end_growth=0.04, cases=[
    dict(name="base, 10%", hold=0, end_margin=0.25, discount=0.10),
    dict(name="base, 8%", hold=0, end_margin=0.25, discount=0.08),
    dict(name="strong, 10%", hold=5, end_margin=0.30, discount=0.10),
    dict(name="strong, 8%", hold=5, end_margin=0.30, discount=0.08),
])


def carried_ps(growth, margin, years, end_growth, hold, end_margin, discount, flat=None):
    """Value today, per dollar of today's sales, of the profits that follow. `flat` keeps one growth rate for all the years."""
    sales, value = 1.0, 0.0
    for y in range(1, years + 1):
        fade = max(0, y - hold) / max(1, years - hold)
        g = flat if flat is not None else growth + (end_growth - growth) * fade
        sales *= 1 + g
        m = margin + (end_margin - margin) * y / years
        value += sales * m / (1 + discount) ** y
    return value + sales * end_margin * (1 + end_growth) / (discount - end_growth) / (1 + discount) ** years


def number(frame, column):
    return pd.to_numeric(frame[column], errors="coerce") if column in frame else pd.Series(np.nan, index=frame.index)


def bars(data, symbols, count=1200):
    close = {}
    for i in range(0, len(symbols), 5):
        for item in data.market_data.get_batch_history_bar(symbols[i:i + 5], "US_STOCK", "D", count=str(count)).json()["result"]:
            b = pd.DataFrame(item.get("result") or [])
            if len(b):
                day = pd.to_datetime(b.time, utc=True).dt.tz_convert("America/New_York").dt.normalize().dt.tz_localize(None)
                close[item["symbol"]] = pd.Series(b.close.astype(float).values, index=day).sort_index()
    return close


def one_name(data, symbol, close):
    inc = pd.DataFrame(data.fundamentals.get_financials_income(symbol, type="QUARTERLY", count=20).json())
    inc = inc.assign(pub=pd.to_datetime(inc.publish_date), end=pd.to_datetime(inc.end_date)).sort_values("end")
    inc = inc[inc.pub.notna()]
    rev, shares, op = number(inc, "total_revenue"), number(inc, "diluted_avg_shares"), number(inc, "op_income")
    sps = pd.Series((rev / shares).rolling(4).sum().values, index=inc.pub.values).dropna().groupby(level=0).last().sort_index()
    ps = (close / as_of(sps, close.index)).dropna()
    rank = trailing_rank(ps) * 100
    r4, o4 = rev.rolling(4).sum(), op.rolling(4).sum()
    bal = pd.DataFrame(data.fundamentals.get_financials_balance_sheet(symbol, type="QUARTERLY", count=2).json())
    last = bal.assign(end=pd.to_datetime(bal.end_date)).sort_values("end").iloc[-1]
    out_shares = float(last["common_shares_out"])
    flow = pd.DataFrame(data.fundamentals.get_financials_cashflow(symbol, type="QUARTERLY", count=5).json())
    flow = flow.assign(end=pd.to_datetime(flow.end_date)).sort_values("end").iloc[-4:]
    at = lambda series, day: float(series[:day].iloc[-1]) if len(series[:day]) else np.nan
    return dict(symbol=symbol, close_before=at(close, BEFORE), close_after=at(close, AFTER),
                cap_before=at(close, BEFORE) * out_shares / BN, cap_after=at(close, AFTER) * out_shares / BN,
                sales=r4.iloc[-1] / BN, growth=(r4.iloc[-1] / r4.iloc[-5] - 1) * 100 if len(r4.dropna()) >= 5 else np.nan,
                margin=o4.iloc[-1] / r4.iloc[-1] * 100, profit=o4.iloc[-1] / BN,
                net=number(inc, "net_income").rolling(4).sum().iloc[-1] / BN, equity=float(pd.to_numeric(last["total_equity"], errors="coerce")) / BN,
                fcf=(number(flow, "cfo").sum() + number(flow, "capex").sum()) / BN,
                ps=at(ps, AFTER), ps_mid=float(ps[:AFTER].iloc[-500:].median()), rank_before=at(rank, BEFORE), rank_after=at(rank, AFTER),
                last_pub=str(inc.pub.max().date()))


def main():
    data = DataClient(make_client())
    close = bars(data, NAMES + ETFS)
    rows = []
    for s in NAMES:
        try:
            rows.append(one_name(data, s, close[s]))
        except Exception as e:
            rows.append(dict(symbol=s, note=str(e)[:80]))
    t = pd.DataFrame(rows).set_index("symbol")
    t["move"] = (t.close_after / t.close_before - 1) * 100
    t["added"] = t.cap_after - t.cap_before
    pd.set_option("display.width", 220)
    print(f"closes {BEFORE} -> {AFTER}; billions of dollars")
    print(t[["cap_before", "cap_after", "added", "move", "sales", "growth", "margin", "ps", "ps_mid", "rank_before", "rank_after", "last_pub"]]
          .sort_values("cap_after", ascending=False).round(1).to_string())

    ok = t.dropna(subset=["cap_after", "sales"])
    cap0, cap1, sales, profit = ok.cap_before.sum(), ok.cap_after.sum(), ok.sales.sum(), ok.profit.sum()
    etf = {e: dict(before=float(close[e][:BEFORE].iloc[-1]), after=float(close[e][:AFTER].iloc[-1])) for e in ETFS if e in close}
    for e in etf.values():
        e["move"] = (e["after"] / e["before"] - 1) * 100
    facts = dict(before=BEFORE, after=AFTER, names=len(ok), cap_before=cap0, cap_after=cap1, added=cap1 - cap0, move=(cap1 / cap0 - 1) * 100,
                 median_move=float(ok.move.median()), sales=sales, profit=profit, margin=profit / sales * 100,
                 ps_before=cap0 / sales, ps_after=cap1 / sales, ps_mid_median=float(ok.ps_mid.median()), ps_median=float(ok.ps.median()),
                 rank_median_before=float(ok.rank_before.median()), rank_median_after=float(ok.rank_after.median()),
                 rank80=int((ok.rank_after >= 80).sum()), rank95=int((ok.rank_after >= 95).sum()), ranked=int(ok.rank_after.notna().sum()),
                 growth_weighted=float((ok.growth * ok.sales).sum() / ok.sales[ok.growth.notna()].sum()),
                 security_spend=SECURITY_SPEND, base_share=sales / SECURITY_SPEND * 100, etf=etf,
                 pqc_market_2026=PQC_MARKET_2026, pqc_market_2031=PQC_MARKET_2031)

    a = ASSUME
    annuity = (1 - (1 + a["discount"]) ** -a["years"]) / a["discount"]        # value today of 1 a year for the migration's years
    base = sales / SECURITY_SPEND
    cases = []
    for k in a["share_cases"]:
        share = base * k
        lo, hi = a["sales_lo"] * share, a["sales_hi"] * share                # added sales a year
        cases.append(dict(times=k, share=share * 100, sales_lo=lo, sales_hi=hi, lift_lo=lo / sales * 100, lift_hi=hi / sales * 100,
                          once_lo=lo * a["margin"] * annuity, once_hi=hi * a["margin"] * annuity,          # ten years, then nothing
                          kept_lo=lo * facts["ps_before"], kept_hi=hi * facts["ps_before"]))               # valued like the sales they have
    added = facts["added"]
    estimate = dict(assume=dict(a, share_cases=list(a["share_cases"])), annuity=annuity, cases=cases,
                    # the sales a year that the added market value stands for, read both ways
                    implied_kept=added / facts["ps_before"], implied_once=added / (a["margin"] * annuity),
                    implied_kept_share_lo=added / facts["ps_before"] / a["sales_hi"] * 100, implied_kept_share_hi=added / facts["ps_before"] / a["sales_lo"] * 100,
                    # the whole post-quantum market forecast for 2031, taken by the 22 names alone and valued like the sales they have
                    whole_market_2031=PQC_MARKET_2031 * facts["ps_before"],
                    # the sales the migration would have to hand out a year for the added value to be fair at the base share
                    needed_sales=added / facts["ps_before"] / base)

    print(f"\n{facts['names']} names: cap {cap0:.0f} -> {cap1:.0f} (+{added:.0f}, {facts['move']:+.1f}%), median move {facts['median_move']:+.1f}%")
    print(f"sales {sales:.1f}, operating profit {profit:.1f} ({facts['margin']:.1f}%), growth {facts['growth_weighted']:.1f}%")
    print(f"cap / sales {facts['ps_before']:.1f} -> {facts['ps_after']:.1f}; median own P/S {facts['ps_median']:.1f} vs two-year middle {facts['ps_mid_median']:.1f}")
    print(f"rank median {facts['rank_median_before']:.0f} -> {facts['rank_median_after']:.0f}; >=80: {facts['rank80']}, >=95: {facts['rank95']} of {facts['ranked']}")
    print(f"part of world security spending: {facts['base_share']:.1f}%")
    print("ETFs:", {k: round(v["move"], 1) for k, v in etf.items()})
    print(f"\nannuity {annuity:.2f}")
    print(pd.DataFrame(cases).round(2).to_string(index=False))
    print(f"added value stands for sales of {estimate['implied_kept']:.1f} a year if kept, {estimate['implied_once']:.1f} a year if it ends with the migration")
    print(f"as a part of the migration's sales (kept): {estimate['implied_kept_share_lo']:.0f}% to {estimate['implied_kept_share_hi']:.0f}%")
    print(f"whole 2031 market valued like their sales: {estimate['whole_market_2031']:.0f}; sales the migration must hand out at the base share: {estimate['needed_sales']:.0f} a year")

    net, equity, fcf = ok.net.sum(), ok.equity.sum(), ok.fcf.sum()
    level = dict(net=net, equity=equity, fcf=fcf, per=cap1 / net, pbr=cap1 / equity, pfcf=cap1 / fcf, fcf_margin=fcf / sales * 100,
                 net_margin=net / sales * 100, pbr_median=float((ok.cap_after / ok.equity)[ok.equity > 0].median()),
                 equity_negative=[s for s in ok.index if ok.equity[s] <= 0], net_negative=[s for s in ok.index if ok.net[s] <= 0])
    g0, m0 = facts["growth_weighted"] / 100, facts["margin"] / 100
    carry = []
    for c in CARRY["cases"]:
        kw = dict(years=CARRY["years"], end_growth=CARRY["end_growth"], hold=c["hold"], end_margin=c["end_margin"], discount=c["discount"])
        ps = carried_ps(g0, m0, **kw)
        lo, hi = 0.0, 1.0                                             # the one growth rate, kept for all the years, that today's price needs
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if carried_ps(g0, m0, flat=mid, **kw) < facts["ps_after"] else (lo, mid)
        carry.append(dict(c, ps=ps, part_of_price=ps / facts["ps_after"] * 100, needed_growth=lo * 100))
    level.update(carry=carry, carry_assume=dict(years=CARRY["years"], end_growth=CARRY["end_growth"], growth=g0, margin=m0),
                 years_to_10=float(np.log(facts["ps_after"] / 10) / np.log(1 + g0)))
    print(f"\nPER {level['per']:.0f}, PBR {level['pbr']:.1f} (median {level['pbr_median']:.1f}; equity <= 0: {level['equity_negative']}), "
          f"price / free cash flow {level['pfcf']:.0f}; net margin {level['net_margin']:.1f}%, free cash flow {level['fcf_margin']:.1f}% of sales")
    print(pd.DataFrame(carry).round(2).to_string(index=False))
    print(f"years of flat prices for PSR {facts['ps_after']:.1f} to reach 10 at today's growth: {level['years_to_10']:.1f}")

    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v
    names = [{k: clean(v) for k, v in r.items()} for r in t.reset_index().to_dict("records")]
    with open(os.path.join(HERE, "cache", "pqc_etf_value.json"), "w") as f:
        json.dump(dict(facts=facts, names=names, estimate=estimate, level=level), f, ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
