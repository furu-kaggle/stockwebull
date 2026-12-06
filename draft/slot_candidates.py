"""Candidates for the three one-name slots (defense, restaurants, drinks), found through the sector funds.

research/slot_etfs.json lists, for each slot, the funds of that kind of business and what they hold (read from the
funds' pages on the day in the file). Every company held by one of the funds, or named in the file's `extra` list,
is a candidate. For each candidate and each fund:
  buy        whether Webull Japan lets us buy it, and in fractions
  link       correlation of weekly returns with the security basket (the plan's 22 names, equal weight) over two years
  bad        average return on the days the basket fell 2% or more since 2022-02; cloud_bad, on the days the three big
             clouds (AMZN, MSFT, GOOGL) fell 2.5% or more
  windows    return through each of seven past sell-offs (lineup.WINDOWS, dividends included): how many it rose in,
             and the average
  now        PER, PSR, the PSR's rank in its own two years, sales growth, operating margin, market value, dividend
             yield, distance from the one-year high
A candidate passes when it can be bought in fractions, is worth $10 billion or more, was there for at least five of
the seven sell-offs, lost less than 0.7% on the basket's bad days, rose in at least half of the sell-offs it saw,
is not stretched (rank below 80), and has growing sales and an operating profit.
Three things are set aside rather than judged: a price file that ends before the last session is read again; a name
whose close fell by half or more in one day of the last year is marked "price series broken" (an unadjusted change in
the shares behind a depositary receipt looks like that); and a name the source file lists under `other_currency`
keeps its rank, growth and margin but not its market value, PER or PSR, because its statements are not in dollars.
A ticker the source file lists under `other_company` means a different company at the broker (its name there was
read and did not match), so it counts as not found.

Writes cache/slot_candidates.csv and cache/slot_candidates.json; prints the tables.
Usage: python draft/slot_candidates.py [--refresh]
"""
import json
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from webull.data.data_client import DataClient

from _client import make_client
from lineup import WINDOWS
from long_history import prices
from pqc_etf_value import NAMES, bars, one_name
from quantum_check import buyable

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "research", "slot_etfs.json")
FUND = os.path.join(HERE, "cache", "slot_candidates_fund.pkl")
BUY = os.path.join(HERE, "cache", "slot_candidates_buy.pkl")
CLOUDS = ["AMZN", "MSFT", "GOOGL"]
BN = 1e9
RULE = dict(cap=10.0, seen=5, bad=-0.7, rose=0.5, rank=80.0)


def price_stats(adj, close, basket, cloud, wk_basket):
    """The price columns of one name. `adj` includes dividends, `close` does not."""
    r = adj.pct_change()
    bad, cloud_bad = basket[basket <= -0.02].index, cloud[cloud <= -0.025].index
    out = dict(since=str(adj.index[0].date()), link=adj.resample("W-FRI").last().pct_change().iloc[-104:].corr(wk_basket.iloc[-104:]),
               bad=r.reindex(bad).mean() * 100, bad_up=(r.reindex(bad).dropna() > 0).mean() * 100,
               cloud_bad=r.reindex(cloud_bad).mean() * 100, vol=r.iloc[-250:].std() * np.sqrt(250) * 100,
               year=(adj.iloc[-1] / adj.iloc[-251] - 1) * 100 if len(adj) > 251 else np.nan,
               off_high=(close.iloc[-1] / close.iloc[-250:].max() - 1) * 100,
               dividend=((adj.iloc[-1] / adj.iloc[-251]) / (close.iloc[-1] / close.iloc[-251]) - 1) * 100 if len(adj) > 251 else np.nan)
    seen = []
    for i, (name, (a, b)) in enumerate(WINDOWS.items(), 1):
        ok = len(adj[:a]) > 0 and adj.index[0] <= pd.Timestamp(a)
        out[f"w{i}"] = (adj[:b].iloc[-1] / adj[:a].iloc[-1] - 1) * 100 if ok else np.nan
        if ok:
            seen.append(out[f"w{i}"])
    out.update(seen=len(seen), rose=sum(x > 0 for x in seen), w_avg=float(np.mean(seen)) if seen else np.nan, last=str(close.index[-1].date()))
    worst = close.pct_change().iloc[-250:]
    if worst.min() <= -0.5:
        out.update(price_break=str(worst.idxmin().date()), year=np.nan, off_high=np.nan, vol=np.nan)
    return out


def main():
    refresh = "--refresh" in sys.argv
    src = json.load(open(SOURCE))
    data = DataClient(make_client())
    web = pd.DataFrame(bars(data, NAMES + CLOUDS)).sort_index().pct_change()
    basket, cloud = web[NAMES].mean(axis=1), web[CLOUDS].mean(axis=1)
    wk_basket = (1 + basket.fillna(0)).cumprod().resample("W-FRI").last().pct_change()
    fund = pickle.load(open(FUND, "rb")) if os.path.exists(FUND) and not refresh else {}
    bought = pickle.load(open(BUY, "rb")) if os.path.exists(BUY) and not refresh else {}

    rows = []
    for sector, spec in src["sectors"].items():
        held = {}                                                     # candidate -> {fund: weight}
        for etf, e in spec["etfs"].items():
            for sym, w in e.get("holdings", {}).items():
                if sym not in spec.get("skip", []):
                    held.setdefault(sym, {})[etf] = w
        for sym in spec.get("extra", []):
            held.setdefault(sym, {})
        names = [(s, "stock") for s in held] + [(e, "fund") for e in spec["etfs"]]
        can = bought[sector] if sector in bought else buyable(data, [s for s, _ in names])
        for attempt in range(4):                                      # the broker refuses some when asked too fast: ask those again
            again = [s for s, _ in names if str(can.status.get(s)).startswith("error")]
            if not again:
                break
            time.sleep(15)
            can = pd.concat([can.drop(index=again), buyable(data, again)])
        bought[sector] = can
        pickle.dump(bought, open(BUY, "wb"))
        can = can.copy()
        for sym in spec.get("other_company", []):                     # the broker's ticker of that name is a different company
            can.loc[sym] = dict(status="none", fractions=None, name=None)
        webull = {}
        known = [s for s, k in names if k == "stock" and can.status.get(s) not in (None, "none") and not str(can.status.get(s)).startswith("error")]
        for i in range(0, len(known), 5):                             # one unknown ticker fails its whole batch, so fall back to one at a time
            try:
                webull.update(bars(data, known[i:i + 5]))
            except Exception:
                for s in known[i:i + 5]:
                    try:
                        webull.update(bars(data, [s]))
                    except Exception:
                        pass
        for sym, kind in names:
            route = next((r for r, members in spec.get("routes", {}).items() if sym in members), "")
            row = dict(sector=sector, symbol=sym, kind=kind, route=route, funds=len(held.get(sym, {})), top_weight=max(held.get(sym, {}).values(), default=np.nan),
                       in_funds=" ".join(sorted(held.get(sym, {}))), status=can.status.get(sym), fractions=can.fractions.get(sym), name=can.name.get(sym) if "name" in can else None)
            try:
                p = prices([sym.replace(".", "-")], refresh=refresh)
                if p["close"].index[-1] < basket.index[-1]:              # cached before the last session
                    p = prices([sym.replace(".", "-")], refresh=True)
                row.update(price_stats(p["adj"].iloc[:, 0].dropna(), p["close"].iloc[:, 0].dropna(), basket, cloud, wk_basket))
            except Exception as e:
                row["note"] = "no prices: " + str(e)[:40]
            if kind == "stock" and sym in webull:
                try:
                    if sym not in fund:
                        fund[sym] = one_name(data, sym, webull[sym])
                        time.sleep(0.1)
                    f = fund[sym]
                    row.update(cap=f["cap_after"], per=f["cap_after"] / f["net"] if f["net"] > 0 else np.nan, psr=f["ps"], rank=f["rank_after"],
                               growth=f["growth"] if np.isfinite(f["growth"]) else np.nan, margin=f["margin"], sales=f["sales"])
                    if sym in spec.get("other_currency", []):
                        row.update(cap=np.nan, per=np.nan, psr=np.nan, sales=np.nan, books="other currency")
                except Exception as e:
                    row["note"] = (row.get("note", "") + " no statements: " + str(e)[:40]).strip()
            rows.append(row)
        pickle.dump(fund, open(FUND, "wb"))
    t = pd.DataFrame(rows)

    def verdict(r):
        if r.kind != "stock":
            return ""
        why = []
        if r.status != "OC" or r.fractions is not True:                # OC: open for trading at Webull Japan; NT: not traded there
            why.append("not in fractions at Webull Japan")
        if isinstance(r.get("price_break"), str):
            why.append("price series broken")
        if r.get("books") == "other currency":
            why.append("books in another currency")
        elif not r.get("cap", np.nan) >= RULE["cap"]:
            why.append("small")
        if not r.get("seen", 0) >= RULE["seen"]:
            why.append("short history")
        if not r.get("bad", -9) >= RULE["bad"]:
            why.append("falls with security")
        if not (r.get("seen", 0) and r.get("rose", 0) / max(r.get("seen", 1), 1) >= RULE["rose"]):
            why.append("fell in most sell-offs")
        if not r.get("rank", 100) < RULE["rank"]:
            why.append("stretched")
        if not (r.get("growth", -1) >= 0 and r.get("margin", -1) > 0):
            why.append("sales or profit not growing")
        return "pass" if not why else "; ".join(why)

    print("statuses seen:", t.status.value_counts(dropna=False).to_dict(), "fractions:", t.fractions.value_counts(dropna=False).to_dict())
    t["verdict"] = t.apply(verdict, axis=1)
    t["score"] = t.groupby("sector").bad.rank(pct=True) + t.groupby("sector").w_avg.rank(pct=True)
    t.to_csv(os.path.join(HERE, "cache", "slot_candidates.csv"), index=False)
    pd.set_option("display.width", 260, "display.max_rows", 400)
    cols = ["symbol", "route", "funds", "top_weight", "status", "fractions", "cap", "link", "bad", "cloud_bad", "seen", "rose", "w_avg", "vol", "year", "off_high",
            "dividend", "per", "psr", "rank", "growth", "margin", "verdict"]
    for sector in src["sectors"]:
        s = t[t.sector == sector]
        print(f"\n== {sector}: funds")
        print(s[s.kind == "fund"][["symbol", "status", "fractions", "link", "bad", "cloud_bad", "seen", "rose", "w_avg", "vol", "year", "off_high", "dividend"]].round(1).to_string(index=False))
        print(f"\n== {sector}: {int((s.kind == 'stock').sum())} candidates, {int((s.verdict == 'pass').sum())} pass")
        print(s[s.kind == "stock"].sort_values(["score"], ascending=False)[cols].round(1).to_string(index=False))
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v
    with open(os.path.join(HERE, "cache", "slot_candidates.json"), "w") as f:
        json.dump(dict(asof=src.get("asof"), rule=RULE, windows=list(WINDOWS), rows=[{k: clean(v) for k, v in r.items()} for r in t.to_dict("records")]),
                  f, ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
