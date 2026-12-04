"""Hour by hour, what the account was worth since the plan began: cash, holdings and the total.

Shares held at each hour come from the fills (fills.py). Prices are Webull's hourly bars of the regular US session:
one point at the open (the first bar's opening price) and one at the end of every bar, so about eight points a day.
Cash is worked backwards from the balance now: the cash now plus everything spent after that hour (every fill so far
is a purchase; the fills carry no fees, and the balance has matched them to the cent).
Nothing is plotted outside the regular session: the shares are not priced there.

Writes cache/asset_hourly.json as {rows, meta} for the chart page; the meta carries this script.
The page is https://claude.ai/artifact/BNdYkjLu2CiP6TvLbd9Meb (its HTML is kept in research/asset_hourly.html).
To bring it up to date: run this, upload the JSON to that page as a new file, point the page's "assets" source at
the new upload (with the time of the update), and delete the upload it replaces.
Usage: python draft/asset_hourly.py
"""
import json
import os

import pandas as pd
from webull.data.data_client import DataClient
from webull.trade.trade_client import TradeClient

from _client import make_client
from fills import load_fills

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cache", "asset_hourly.json")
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
    rows = []
    for t, price in px.iterrows():
        done = fills[fills.utc <= t]
        shares = (done.qty * done.sign).groupby(done.symbol).sum()
        holdings = float((shares * price.reindex(shares.index)).sum())
        cost = float((done.dollars * done.sign).sum())                                   # dollars put into shares so far
        cash = cash_now + float((fills.dollars * fills.sign).sum()) - cost               # the cash now plus what was spent after this hour
        rows.append(dict(time=t.strftime("%Y-%m-%dT%H:%M:%SZ"), tokyo=t.tz_convert(TOKYO).strftime("%m/%d %H:%M"), us_day=t.tz_convert(NY).strftime("%Y-%m-%d"),
                         total=round(cash + holdings, 2), holdings=round(holdings, 2), cash=round(cash, 2), cost=round(cost, 2), gain=round(holdings - cost, 2)))
    return rows, fills


def main():
    rows, fills = build()
    meta = [{"label": "asset_hourly.py", "value": open(os.path.abspath(__file__)).read(), "type": "code", "lang": "python"},
            {"label": "Input", "value": f"Webull の約定の記録（{len(fills)}件、{fills.time.min():%Y-%m-%d} から）と、通常取引の時間の1時間足"}]
    json.dump({"rows": rows, "meta": meta}, open(OUT, "w"), ensure_ascii=False)
    t = pd.DataFrame(rows)
    print(len(t), "points", t.time.iloc[0], "to", t.time.iloc[-1])
    print(t.groupby("us_day").agg(points=("total", "count"), open=("total", "first"), close=("total", "last"), low=("total", "min"), high=("total", "max"), cost=("cost", "last"), gain=("gain", "last")).to_string())
    print("first", rows[0]); print("last", rows[-1])


if __name__ == "__main__":
    main()
