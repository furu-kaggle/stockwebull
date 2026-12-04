"""Hour by hour, what the account was worth since the plan began: cash, holdings and the total, and each holding.

Shares held at each hour come from the fills (fills.py). Prices are Webull's hourly bars of the regular US session:
one point at the open (the first bar's opening price) and one at the end of every bar, so about eight points a day.
Cash is worked backwards from the balance now: the cash now plus everything spent after that hour (every fill so far
is a purchase; the fills carry no fees, and the balance has matched them to the cent).
Nothing is plotted outside the regular session: the shares are not priced there.

Against the indexes: the same dollars put into an index fund at the same moments. For every fill, the fund's price
at that moment (five-minute bars) says how many units the fill's dollars would have bought; those units are then
valued on the same hourly bars as the holdings. The dollars put in are identical, so the gains compare directly.
Five-minute bars reach back only about fifteen trading days, so each fill is priced once, soon after it happens,
and kept in bench_fills.csv. Dividends are left out on both sides.

Writes three files for the chart page, each as {rows, meta} with this script in the meta:
  cache/asset_hourly.json      one row an hour for the account (the page's "assets" source)
  cache/asset_by_symbol.json   one row an hour for every symbol ever bought: shares, price, value, dollars put in,
                               and which part of the plan it belongs to (the page's "positions" source)
  cache/asset_vs_index.json    one row an hour for the holdings and for each index fund bought the same way
                               (the page's "bench" source)
The page is https://claude.ai/artifact/BNdYkjLu2CiP6TvLbd9Meb (its HTML is kept in research/asset_hourly.html).
To bring it up to date: run this, upload the JSON files to that page as new files, point the sources at the
new uploads (with the time of the update), and delete the uploads they replace.
Usage: python draft/asset_hourly.py
"""
import json
import os

import pandas as pd
from webull.data.data_client import DataClient
from webull.trade.trade_client import TradeClient

from _client import make_client
from fills import load_fills
from plan_live import CORE, ROTATE, SLOTS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cache", "asset_hourly.json")
OUT_SYMBOLS = os.path.join(HERE, "cache", "asset_by_symbol.json")
OUT_BENCH = os.path.join(HERE, "cache", "asset_vs_index.json")
BENCH_FILLS = os.path.join(HERE, "bench_fills.csv")
BENCH = {"QQQ": "ナスダック100（QQQ）", "SPY": "S&P 500（SPY）", "CIBR": "サイバーセキュリティETF（CIBR）"}   # funds that follow each index
NY, TOKYO = "America/New_York", "Asia/Tokyo"


def hourly_prices(data, symbols, count=300):
    """Price of each symbol at the open and at the end of each hourly bar (UTC index)."""
    out = {}
    for sym in symbols:
        bars = data.market_data.get_history_bar(sym, "US_STOCK", "M60", count=str(count), trading_sessions=["RTH"]).json()["result"][0]["result"]
        t = pd.DataFrame(bars)
        t["start"] = pd.to_datetime(t.time, utc=True)
        t = t.sort_values("start").reset_index(drop=True)
        day = t.start.dt.tz_convert(NY).dt.date
        nxt = t.start.shift(-1).where(day.shift(-1) == day)                              # the next bar of the same session
        last = t.start + pd.to_timedelta(t.start.dt.minute.map(lambda m: 60 if m == 0 else 30), unit="m")   # the last bar runs to the close
        t["end"] = nxt.fillna(last)
        first = t[day != day.shift(1)]
        points = pd.concat([pd.Series(first.open.astype(float).values, index=first.start.values), pd.Series(t.close.astype(float).values, index=t.end.values)])
        out[sym] = points[~points.index.duplicated(keep="last")].sort_index()
    return pd.DataFrame(out).sort_index().ffill()


def bench_buys(data, fills):
    """The price of each index fund at the moment of every fill: {(order_id, fund): price}, kept in bench_fills.csv."""
    known = pd.read_csv(BENCH_FILLS) if os.path.exists(BENCH_FILLS) else pd.DataFrame(columns=["order_id", "symbol", "price"])
    have = set(zip(known.order_id, known.symbol))
    rows = []
    for sym in BENCH:
        new = fills[[(o, sym) not in have for o in fills.order_id]]
        if not len(new):
            continue
        bars = pd.DataFrame(data.market_data.get_history_bar(sym, "US_STOCK", "M5", count="1200", trading_sessions=["RTH"]).json()["result"][0]["result"])
        bars["start"] = pd.to_datetime(bars.time, utc=True)
        for f in new.itertuples():
            bar = bars[(bars.start <= f.utc) & (f.utc < bars.start + pd.Timedelta(minutes=5))]
            if not len(bar):
                print(f"no five-minute bar of {sym} for the fill at {f.utc}: priced from the hourly bars instead")
                continue
            b = bar.iloc[0]
            part = (f.utc - b.start) / pd.Timedelta(minutes=5)                             # how far into the bar the fill came
            rows.append(dict(order_id=f.order_id, symbol=sym, price=round(float(b.open) + (float(b.close) - float(b.open)) * part, 4)))
    if rows:
        known = pd.concat([known, pd.DataFrame(rows)], ignore_index=True)
        known.to_csv(BENCH_FILLS, index=False)
    return {(r.order_id, r.symbol): float(r.price) for r in known.itertuples()}


def group_of(symbol):
    """The part of the plan a holding belongs to: the two core names, other security names, a slot, or quantum."""
    if symbol in CORE:
        return "core"
    if symbol in ROTATE["quantum"]:
        return "quantum"
    return "slots" if symbol in SLOTS else "security"


def build():
    client = make_client()
    data, trade = DataClient(client), TradeClient(client)
    fills = load_fills()
    fills["utc"] = fills.time.dt.tz_localize(NY).dt.tz_convert("UTC")
    fills["sign"] = fills.side.map({"BUY": 1, "SELL": -1})
    account = trade.account_v2.get_account_list().json()[0]["account_id"]
    cur = {c["currency"]: c for c in trade.account_v2.get_account_balance(account).json().get("account_currency_assets", [])}
    cash_now = float(cur.get("USD", {}).get("cash_balance", 0))

    px = hourly_prices(data, sorted(fills.symbol.unique()))
    px.index = pd.to_datetime(px.index, utc=True)
    px = px[px.index >= fills.utc.min().floor("D")]
    bench_px = hourly_prices(data, list(BENCH))
    bench_px.index = pd.to_datetime(bench_px.index, utc=True)
    bench_px = bench_px.reindex(px.index.union(bench_px.index)).ffill().bfill()
    bought_at = bench_buys(data, fills)
    for sym in BENCH:                                                                    # units of the fund each fill's dollars would have bought
        at_fill = [bought_at.get((f.order_id, sym)) or float(bench_px[sym][bench_px.index >= f.utc].iloc[0]) for f in fills.itertuples()]
        fills["units_" + sym] = fills.dollars * fills.sign / at_fill
    rows, by_symbol, against = [], [], []
    for t, price in px.iterrows():
        done = fills[fills.utc <= t]
        when = dict(time=t.strftime("%Y-%m-%dT%H:%M:%SZ"), tokyo=t.tz_convert(TOKYO).strftime("%m/%d %H:%M"), us_day=t.tz_convert(NY).strftime("%Y-%m-%d"))
        for sym in px.columns:
            mine = done[done.symbol == sym]
            held, put_in = float((mine.qty * mine.sign).sum()), float((mine.dollars * mine.sign).sum())
            value = held * float(price[sym]) if held else 0.0
            by_symbol.append(dict(**when, symbol=sym, group=group_of(sym), buys=int((mine.sign > 0).sum()), shares=round(held, 5),
                                  price=None if pd.isna(price[sym]) else round(float(price[sym]), 2), value=round(value, 4), cost=round(put_in, 4), gain=round(value - put_in, 4)))
        shares = (done.qty * done.sign).groupby(done.symbol).sum()
        holdings = float((shares * price.reindex(shares.index)).sum())
        cost = float((done.dollars * done.sign).sum())                                   # dollars put into shares so far
        cash = cash_now + float((fills.dollars * fills.sign).sum()) - cost               # the cash now plus what was spent after this hour
        rows.append(dict(**when, total=round(cash + holdings, 2), holdings=round(holdings, 2), cash=round(cash, 2), cost=round(cost, 2), gain=round(holdings - cost, 2)))
        against.append(dict(**when, name="portfolio", label="積み立て（実際の保有株）", price=None, value=round(holdings, 4), cost=round(cost, 4), gain=round(holdings - cost, 4)))
        for sym, label in BENCH.items():
            worth = float(done["units_" + sym].sum()) * float(bench_px[sym].loc[t])
            against.append(dict(**when, name=sym, label=label, price=round(float(bench_px[sym].loc[t]), 2), value=round(worth, 4), cost=round(cost, 4), gain=round(worth - cost, 4)))
    return rows, by_symbol, against, fills


def main():
    rows, by_symbol, against, fills = build()
    meta = [{"label": "asset_hourly.py", "value": open(os.path.abspath(__file__)).read(), "type": "code", "lang": "python"},
            {"label": "Input", "value": f"Webull の約定の記録（{len(fills)}件、{fills.time.min():%Y-%m-%d} から）と、通常取引の時間の1時間足"}]
    json.dump({"rows": rows, "meta": meta}, open(OUT, "w"), ensure_ascii=False)
    json.dump({"rows": by_symbol, "meta": meta}, open(OUT_SYMBOLS, "w"), ensure_ascii=False)
    json.dump({"rows": against, "meta": meta + [{"label": "Index funds", "value": "、".join(BENCH.values()) + "。約定の時刻の値段は5分足、その後の評価は1時間足"}]}, open(OUT_BENCH, "w"), ensure_ascii=False)
    t = pd.DataFrame(rows)
    print(len(t), "points", t.time.iloc[0], "to", t.time.iloc[-1])
    print(t.groupby("us_day").agg(points=("total", "count"), open=("total", "first"), close=("total", "last"), low=("total", "min"), high=("total", "max"), cost=("cost", "last"), gain=("gain", "last")).to_string())
    print("first", rows[0]); print("last", rows[-1])
    now = pd.DataFrame(by_symbol).groupby("symbol").last().sort_values("value", ascending=False)
    print(now[["group", "buys", "shares", "price", "value", "cost", "gain"]].to_string())
    print("symbol rows", len(by_symbol), "sum of values", round(now.value.sum(), 2), "sum of cost", round(now.cost.sum(), 2))
    b = pd.DataFrame(against)
    last = b.groupby("name").last()
    last["gain%"] = (last.gain / last.cost * 100).round(1)
    first = b.groupby("name").first()
    last["fund over the period%"] = ((last.price / first.price - 1) * 100).round(1)
    print(last[["value", "cost", "gain", "gain%", "price", "fund over the period%"]].to_string())
    print(b.groupby(["us_day", "name"]).gain.last().unstack().round(2).to_string())


if __name__ == "__main__":
    main()
