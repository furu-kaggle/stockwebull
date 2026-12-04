"""Who does X already connect to the move to post-quantum cryptography, and who not yet?

The move puts much larger keys and signatures into every TLS handshake, certificate, chip and encryptor.
Each link of that chain has companies that would be paid for the fix (CHAINS below). This script asks X two things:

  --crowd     the cashtags carried by posts about post-quantum cryptography since SINCE (the newest posts and
              the most viewed): which stocks the talk already names
  --names     for every candidate, English posts that carry its cashtag or name together with a quantum word:
              posts a day in November (before the news of 2026-12-02/03) against posts a day since SINCE,
              and the most-viewed post of each
  --read Q    the most-viewed posts for any query since SINCE, to read what is being said

Counting: the newest posts are paged until PAGES pages (about 20 posts each). When a period fills the pages, the
rate is the posts found divided by the time they span; otherwise the posts divided by the whole period.
Posts are kept in cache/x_pqc_chain.csv (--names) and cache/x_pqc_crowd.csv (--crowd).

Usage: python draft/x_pqc_chain.py --crowd | --names | --read "QUERY" [--since 2026-12-02] [--pages 5]
"""
import argparse
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://api.twitterapi.io/twitter/tweet/advanced_search"
QUANTUM = '(quantum OR PQC OR "post-quantum" OR "quantum-safe" OR "quantum safe" OR "quantum-resistant" OR "ML-KEM")'
PQC = '("post-quantum" OR "post quantum" OR PQC OR "quantum-safe" OR "quantum safe" OR "quantum resistant" OR "quantum-resistant")'
BASE = ("2026-11-01", "2026-12-01")                                # before the news
# link of the chain -> {ticker or label: what to search for besides the cashtag}. A label in lower case is not listed.
CHAINS = {
    "A proxy in front of old apps (load balancers, CDNs)": {"FFIV": '"F5 Networks" OR "BIG-IP"', "ATEN": '"A10 Networks"', "RDWR": "Radware", "AKAM": "Akamai", "NET": "Cloudflare", "FSLY": "Fastly"},
    "B firewalls that open TLS to inspect it": {"PANW": '"Palo Alto Networks"', "FTNT": "Fortinet", "CHKP": '"Check Point Software"', "ZS": "Zscaler", "NTSK": "Netskope", "CRWD": "CrowdStrike"},
    "C finding the old cryptography (scanners)": {"QLYS": "Qualys", "TENB": "Tenable", "RPD": "Rapid7", "IBM": "IBM"},
    "D certificates and keys to manage": {"CYBR": "CyberArk OR Venafi", "GDDY": "GoDaddy", "VRSN": "VeriSign", "OKTA": "Okta", "digicert": "DigiCert", "keyfactor": "Keyfactor", "sandboxaq": "SandboxAQ"},
    "E hardware that holds keys (HSMs, cards, secure chips)": {"thales": "Thales", "MRVL": "Marvell", "IFNNY": "Infineon", "NXPI": '"NXP Semiconductors" OR NXP', "STM": "STMicroelectronics OR STMicro", "MCHP": '"Microchip Technology"'},
    "F chips and chip designs for the new algorithms": {"LSCC": '"Lattice Semiconductor"', "RMBS": "Rambus", "LAES": "SEALSQ", "ARQQ": "Arqit"},
    "G testing the new implementations": {"KEYS": "Keysight"},
    "H government encryptors and the people who replace them": {"GD": '"General Dynamics" OR TACLANE', "LHX": "L3Harris", "VSAT": "Viasat", "BAH": '"Booz Allen"', "LDOS": "Leidos", "CACI": "CACI"},
    "quantum computers themselves (for scale)": {"IONQ": "IonQ", "RGTI": "Rigetti", "QBTS": '"D-Wave"', "QUBT": '"Quantum Computing Inc"'},
    "held, no clear link": {"GEN": '"Gen Digital"'},
}


def search(query, start, end, pages, kind="Latest"):
    key, cursor, out, capped = os.environ["TWITTERAPI_IO_SECRET"], "", [], False
    for page in range(pages):
        data, tweets = {}, []
        for attempt in range(4):                                   # the search sometimes comes back empty; ask again before believing it
            try:
                data = requests.get(API, headers={"X-API-Key": key}, params={"query": f"{query} since:{start} until:{end}", "queryType": kind, "cursor": cursor}, timeout=60).json()
                tweets = data.get("tweets", [])
                if tweets or (page > 0 and attempt >= 1):
                    break
            except Exception:
                pass
            time.sleep(2 + attempt)
        out += tweets
        if not tweets or not data.get("has_next_page"):
            break
        cursor = data.get("next_cursor", "")
        capped = page == pages - 1
        time.sleep(0.15)
    rows = [dict(id=str(t["id"]), created=pd.to_datetime(t["createdAt"], format="%a %b %d %H:%M:%S %z %Y"), user=t["author"]["userName"], followers=t["author"].get("followers") or 0,
                 likes=t.get("likeCount") or 0, views=t.get("viewCount") or 0, text=t["text"].replace("\n", " ")) for t in out]
    return pd.DataFrame(rows, columns=["id", "created", "user", "followers", "likes", "views", "text"]).drop_duplicates("id"), capped


def per_day(posts, capped, start, end):
    """Posts a day: over the time the found posts span when the pages filled up, over the whole period otherwise."""
    end_at = min(pd.Timestamp(end, tz="UTC"), pd.Timestamp.now(tz="UTC"))
    days = (end_at - (posts.created.min() if capped and len(posts) else pd.Timestamp(start, tz="UTC"))) / pd.Timedelta(days=1)
    return len(posts) / max(days, 1 / 24)


def one_name(args):
    link, name, words, since, until, pages = args
    tag = f"${name} OR " if name.isupper() else ""
    query = f"({tag}{words}) {QUANTUM} lang:en"
    before, before_capped = search(query, *BASE, pages)
    after, after_capped = search(query, since, until, pages)
    best = after.sort_values("views", ascending=False).head(1)
    row = dict(link=link, name=name, before=len(before), before_day=per_day(before, before_capped, *BASE), after=len(after), after_day=per_day(after, after_capped, since, until),
               after_views=int(after.views.sum()), capped=("b" if before_capped else "") + ("a" if after_capped else ""),
               top=(f"@{best.user.iloc[0]} ({int(best.views.iloc[0]):,} views): {best.text.iloc[0][:230]}" if len(best) else ""))
    return row, pd.concat([before.assign(name=name, period="before"), after.assign(name=name, period="after")])


def names(since, until, pages):
    jobs = [(link, name, words, since, until, pages) for link, members in CHAINS.items() for name, words in members.items()]
    with ThreadPoolExecutor(6) as pool:
        done = list(pool.map(one_name, jobs))
    pd.concat([d[1] for d in done]).to_csv(os.path.join(HERE, "cache", "x_pqc_chain.csv"), index=False)
    t = pd.DataFrame([d[0] for d in done])
    t["times"] = t.after_day / t.before_day.where(t.before_day > 0)
    pd.set_option("display.width", 320, "display.max_colwidth", 240, "display.float_format", "{:.1f}".format)
    print(f"posts with the company and a quantum word: a day in November, a day since {since}, and how many times more (capped: b/a = the pages filled before/after)")
    print(t[["link", "name", "before", "before_day", "after", "after_day", "times", "after_views", "capped"]].to_string(index=False))
    print("\nthe most-viewed post of each since", since)
    for r in t.itertuples():
        if r.top:
            print(f"  {r.name:10} {r.top}")


def crowd(since, until, pages):
    newest, _ = search(f"{PQC} lang:en", since, until, pages * 5)
    viewed, _ = search(f"{PQC} lang:en", since, until, pages, kind="Top")
    stocks, _ = search(f"{PQC} (stock OR stocks OR shares OR ticker OR buy OR invest) lang:en", since, until, pages * 2)
    posts = pd.concat([newest, viewed, stocks]).drop_duplicates("id")
    posts.to_csv(os.path.join(HERE, "cache", "x_pqc_crowd.csv"), index=False)
    rows = [dict(tag=tag.upper(), id=p.id, views=p.views) for p in posts.itertuples() for tag in set(re.findall(r"\$[A-Za-z]{1,5}\b", p.text))]
    tags = pd.DataFrame(rows).groupby("tag").agg(posts=("id", "nunique"), views=("views", "sum")).sort_values(["posts", "views"], ascending=False)
    print(f"{len(posts)} posts about post-quantum cryptography since {since} ({newest.created.min()} to {newest.created.max()} for the newest); {posts.text.str.contains(r'\$[A-Za-z]').sum()} carry a cashtag")
    print(tags.head(45).to_string())
    print("\nthe most-viewed posts")
    for p in posts.sort_values("views", ascending=False).head(25).itertuples():
        print(f"  {p.created:%m-%d %H:%M} @{p.user} ({p.views:,} views, {p.likes} likes): {p.text[:300]}")


def read(query, since, until, pages):
    posts, _ = search(f"{query} lang:en", since, until, pages, kind="Top")
    print(len(posts), "posts for", query)
    for p in posts.sort_values("views", ascending=False).head(30).itertuples():
        print(f"  {p.created:%m-%d %H:%M} @{p.user} ({p.views:,} views, {p.likes} likes): {p.text[:400]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--crowd", action="store_true")
    parser.add_argument("--names", action="store_true")
    parser.add_argument("--read")
    parser.add_argument("--since", default="2026-12-02")
    parser.add_argument("--until", default=(pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
    parser.add_argument("--pages", type=int, default=5)
    args = parser.parse_args()
    if args.crowd:
        crowd(args.since, args.until, args.pages)
    if args.names:
        names(args.since, args.until, args.pages)
    if args.read:
        read(args.read, args.since, args.until, args.pages)


if __name__ == "__main__":
    main()
