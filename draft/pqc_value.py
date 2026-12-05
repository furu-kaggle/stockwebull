"""Are the post-quantum candidates cheap or dear, is the news already in the price, and how strong is the balance sheet?

The plan's own measures, at one close, for names inside and outside the plan's 22:
  rank       price-to-sales rank within the name's own two years (the plan buys nothing at 95 or above, half at 80 or above)
  over_band  how far the close is above the +1 sigma band of 20 days; d5 the 5-day move (the plan buys nothing above
             the band or after +15% in 5 days)
  quality    sales of the last four quarters up 8% or more on the year before, and an operating profit
  value      the rank in words; priced, the price moves in words (see `value_word`, `priced_word`)
Balance sheet (latest quarter) and cash flow (last four quarters), in hundreds of millions of dollars (oku):
  cash       cash and short-term investments; debt, all borrowings; net = cash - debt
  cfo        cash from operations; fcf = cfo - capital spending; buyback, shares bought back net of shares issued
  debt_years debt / cfo; equity_pct, equity / assets; goodwill_pct, (goodwill + intangibles) / assets
  bs         strong: cash covers debt, free cash flow and equity positive; weak: equity or free cash flow not positive,
             or net debt of more than three years of cash from operations; fair: otherwise. bs_note says why
Posts on X come from cache/x_pqc_names.csv (x_pqc_chain.py --names), holdings from cache/asset_by_symbol.json
(asset_hourly.py). Prices and statements come straight from the API, so the plan's caches are not touched.
Writes cache/pqc_value.csv (every name) and cache/pqc_candidates.json ({rows, meta} for the page's names).

Usage: python draft/pqc_value.py [2026-12-03]
"""
import json
import os
import sys

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from indicator_compare import as_of, trailing_rank

HERE = os.path.dirname(os.path.abspath(__file__))
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-03"
# the page's names, with the company's name; the rest are printed for reference only
PAGE = {"PANW": "Palo Alto Networks", "LSCC": "Lattice Semiconductor", "FFIV": "F5", "FTNT": "Fortinet", "QLYS": "Qualys", "TENB": "Tenable",
        "NET": "Cloudflare", "ATEN": "A10 Networks", "AKAM": "Akamai", "RMBS": "Rambus", "NXPI": "NXP Semiconductors", "STM": "STMicroelectronics",
        "MCHP": "Microchip Technology", "CHKP": "Check Point Software"}
OTHERS = ["IBM", "RDWR", "LAES", "ARQQ", "QUBT", "GDDY", "VRSN", "GEN"]
OKU = 1e8


def value_word(rank):
    return "割安" if rank <= 20 else "割安寄り" if rank <= 30 else "ふつう" if rank < 80 else "割高" if rank < 95 else "かなり割高"


def priced_word(d5, d20, over_band):
    if d5 >= 25:
        return "大きく入った"
    if d5 >= 15 and d20 >= 10:
        return "入った"
    return "少し入った" if d5 >= 10 or over_band >= 5 else "入っていない"


def number(frame, column):
    return pd.to_numeric(frame[column], errors="coerce") if column in frame else pd.Series(np.nan, index=frame.index)


def statements(data, symbol, close):
    """Valuation, quality and balance-sheet figures of one name from its quarterly statements."""
    inc = pd.DataFrame(data.fundamentals.get_financials_income(symbol, type="QUARTERLY", count=20).json())
    inc = inc.assign(pub=pd.to_datetime(inc.publish_date), end=pd.to_datetime(inc.end_date)).sort_values("end")
    inc = inc[inc.pub.notna()]
    rev, shares, op = number(inc, "total_revenue"), number(inc, "diluted_avg_shares"), number(inc, "op_income")
    sps = pd.Series((rev / shares).rolling(4).sum().values, index=inc.pub.values).dropna().groupby(level=0).last().sort_index()
    ps = (close / as_of(sps, close.index)).dropna()
    r4, o4 = rev.rolling(4).sum(), op.rolling(4).sum()
    out = dict(ps=ps.iloc[-1], ps_mid=ps.iloc[-500:].median(), rank=(trailing_rank(ps) * 100).iloc[-1], last_pub=str(inc.pub.max().date()),
               growth=(r4.iloc[-1] / r4.iloc[-5] - 1) * 100, margin=o4.iloc[-1] / r4.iloc[-1] * 100, sales=r4.iloc[-1] / OKU)
    out["quality"] = "ok" if out["growth"] >= 8 and o4.iloc[-1] > 0 else "no"

    bal = pd.DataFrame(data.fundamentals.get_financials_balance_sheet(symbol, type="QUARTERLY", count=2).json())
    b = bal.assign(end=pd.to_datetime(bal.end_date)).sort_values("end").iloc[-1]
    get = lambda key: float(b[key]) if key in b and pd.notna(pd.to_numeric(b[key], errors="coerce")) else 0.0
    flow = pd.DataFrame(data.fundamentals.get_financials_cashflow(symbol, type="QUARTERLY", count=5).json())
    flow = flow.assign(end=pd.to_datetime(flow.end_date)).sort_values("end").iloc[-4:]
    cfo, capex, stock = number(flow, "cfo").sum(), number(flow, "capex").sum(), number(flow, "net_stock_iss_ret").sum()
    cash, debt, assets, equity = get("cash_st_invest"), get("total_debt"), get("total_assets"), get("total_equity")
    out.update(currency=b.get("currency", "USD"), bs_date=str(b["end"].date()), cap=close.iloc[-1] * get("common_shares_out") / OKU,
               cash=cash / OKU, debt=debt / OKU, net=(cash - debt) / OKU, long_invest=get("lt_invest") / OKU,
               cfo=cfo / OKU, fcf=(cfo + capex) / OKU, fcf_pct=(cfo + capex) / r4.iloc[-1] * 100, buyback=-stock / OKU,
               debt_years=debt / cfo if cfo > 0 else np.nan, equity_pct=equity / assets * 100,
               goodwill_pct=(get("goodwill_net") + get("intangibles_net")) / assets * 100, flow_quarters=len(flow))
    return out


def balance_words(r):
    """The grade of the balance sheet and the reasons, in words without figures (the figures stand beside them)."""
    covered, earns, own = r["net"] >= 0, r["fcf"] > 0, r["equity_pct"] > 0
    heavy = not covered and not (r["debt_years"] <= 3)             # also when cash from operations is not positive
    grade = "強い" if covered and earns and own else "弱い" if not own or not earns or heavy else "ふつう"
    why = ["借金が無い。" if r["debt"] < 0.05 else "現金が借金を上回る。" if covered else
           "借金が現金を上回り、返すには営業で稼ぐ現金の3年分より多くかかる。" if heavy else "借金が現金を上回るが、営業で稼ぐ現金の3年分以内に収まる。"]
    if covered and r["debt"] >= 0.05 and not (r["debt_years"] <= 3):
        why.append("ただし借金そのものは営業で稼ぐ現金の3年分を超える。")
    if r["long_invest"] >= 0.5 * r["cash"] and r["long_invest"] >= 0.05:
        why.append("ほかに長期の運用資産も持つ。")
    why.append("設備投資を引くと現金が残らない。" if not earns else
               "設備投資を引いて残る現金は売上の5%に届かず、薄い。" if r["fcf_pct"] < 5 else "設備投資を引いても現金が残る。")
    if not own:
        why.append("自己資本がマイナス。")
    elif r["equity_pct"] < 20:
        why.append("自己資本は資産の2割に届かず、薄い。")
    if r["goodwill_pct"] >= 30:
        why.append("のれんと無形資産が資産の3割を超え、買収で大きくなった分が多い。")
    if r["buyback"] >= 0.05 * r["cap"]:
        why.append("この1年で時価総額の5%以上の自社株を買い戻した。")
    elif r["buyback"] <= -0.05 * r["cap"]:
        why.append("この1年で時価総額の5%以上の株を新しく出した。")
    return grade, "".join(why)


def main():
    data, names = DataClient(make_client()), list(PAGE) + OTHERS
    close = {}
    for i in range(0, len(names), 5):
        for item in data.market_data.get_batch_history_bar(names[i:i + 5], "US_STOCK", "D", count="1200").json()["result"]:
            b = pd.DataFrame(item.get("result") or [])
            if len(b):
                day = pd.to_datetime(b.time, utc=True).dt.tz_convert("America/New_York").dt.normalize().dt.tz_localize(None)
                close[item["symbol"]] = pd.Series(b.close.astype(float).values, index=day).sort_index()[:DAY]
    rows = []
    for s in names:
        c = close.get(s)
        if c is None:
            rows.append(dict(symbol=s, note="no prices"))
            continue
        band = c.rolling(20).mean() + c.rolling(20).std(ddof=0)      # the +1 sigma line of the 20-day Bollinger Bands, as the plan uses it
        row = dict(symbol=s, last=str(c.index[-1].date()), close=c.iloc[-1], d5=(c.iloc[-1] / c.iloc[-6] - 1) * 100, d20=(c.iloc[-1] / c.iloc[-21] - 1) * 100,
                   off_high=(c.iloc[-1] / c.iloc[-300:].max() - 1) * 100, over_band=(c.iloc[-1] / band.iloc[-1] - 1) * 100,
                   z50=((c - c.rolling(50).mean()) / c.rolling(50).std(ddof=0)).iloc[-1])           # sigmas above the middle of the 50-day bands
        try:
            row.update(statements(data, s, c))
            row["value"], row["priced"] = value_word(row["rank"]), priced_word(row["d5"], row["d20"], row["over_band"])
            row["bs"], row["bs_note"] = balance_words(row)
        except Exception as e:
            row["note"] = "no statements: " + str(e)[:60]
        rows.append(row)
    t = pd.DataFrame(rows).set_index("symbol")

    posts = os.path.join(HERE, "cache", "x_pqc_names.csv")
    x = pd.read_csv(posts).set_index("name") if os.path.exists(posts) else pd.DataFrame(columns=["before_day", "after_day", "since"])
    t["x_before"], t["x_after"] = x.before_day.reindex(t.index), x.after_day.reindex(t.index)
    held_path = os.path.join(HERE, "cache", "asset_by_symbol.json")
    held = pd.DataFrame(json.load(open(held_path))["rows"]).sort_values("time").groupby("symbol").value.last() if os.path.exists(held_path) else pd.Series(dtype=float)
    t["held"] = held.reindex(t.index).fillna(0.0)
    t.to_csv(os.path.join(HERE, "cache", "pqc_value.csv"))

    pd.set_option("display.width", 320, "display.max_columns", 60, "display.float_format", "{:.1f}".format)
    print("as of the close of", DAY)
    print(t[["close", "ps", "ps_mid", "rank", "value", "over_band", "d5", "d20", "off_high", "priced", "quality", "growth", "margin", "x_before", "x_after", "held"]].to_string())
    print()
    print(t[["bs_date", "currency", "cap", "cash", "debt", "net", "long_invest", "cfo", "fcf", "fcf_pct", "buyback", "debt_years", "equity_pct", "goodwill_pct", "bs", "flow_quarters"]].to_string())
    print()
    for s in t.index:
        if isinstance(t.loc[s].get("bs_note"), str):
            print(f"{s:5} {t.loc[s, 'bs']}: {t.loc[s, 'bs_note']}")

    # The page's file: figures rounded as the page prints them, so that what is shown equals what is stored.
    page = t.loc[[s for s in PAGE if isinstance(t.loc[s].get("bs"), str)]].copy()
    page.insert(0, "name", [PAGE[s] for s in page.index])
    page["day"] = page["last"]
    page["passes"] = ((page["rank"] < 80) & (page.over_band <= 0) & (page.d5 < 15) & (page.quality == "ok")).map({True: "yes", False: "no"})
    one = ["rank", "ps", "ps_mid", "over_band", "d5", "d20", "off_high", "growth", "margin", "fcf_pct", "equity_pct", "goodwill_pct", "debt_years", "x_before", "x_after",
           "cap", "cash", "debt", "net", "long_invest", "cfo", "fcf", "buyback", "sales"]
    page[one] = page[one].astype(float).round(1)
    page[["close", "held"]] = page[["close", "held"]].astype(float).round(2)
    keep = ["name", "day", "close", "rank", "value", "ps", "ps_mid", "over_band", "d5", "d20", "off_high", "priced", "quality", "growth", "margin", "passes", "x_before", "x_after", "held",
            "bs", "bs_note", "bs_date", "cap", "sales", "cash", "debt", "net", "long_invest", "cfo", "fcf", "fcf_pct", "buyback", "debt_years", "equity_pct", "goodwill_pct", "last_pub"]
    records = json.loads(page.sort_values("rank")[keep].reset_index().to_json(orient="records"))   # NaN becomes null
    since = str(x.since.iloc[0]) if len(x) else ""
    meta = [{"label": "pqc_value.py", "value": open(os.path.abspath(__file__), encoding="utf-8").read(), "type": "code", "lang": "python"},
            {"label": "Prices and statements", "value": f"Webull OpenAPI: daily closes to {DAY}, quarterly income statements, balance sheets and cash flow statements"},
            {"label": "Posts on X", "value": f"twitterapi.io, x_pqc_chain.py --names: English posts with the company and a quantum word, a day, 2026-11-01 to 11-29 against {since} onward"},
            {"label": "Holdings", "value": "asset_hourly.py: the value of each holding at the latest hourly bar"}]
    with open(os.path.join(HERE, "cache", "pqc_candidates.json"), "w", encoding="utf-8") as f:
        json.dump({"rows": records, "meta": meta}, f, ensure_ascii=False, indent=1)
    print(f"\n{len(records)} names written to cache/pqc_candidates.json")


if __name__ == "__main__":
    main()
