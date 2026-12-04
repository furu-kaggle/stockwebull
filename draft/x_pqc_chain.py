"""Who does X already connect to the move to post-quantum cryptography, and who not yet?

The move puts much larger keys and signatures into every TLS handshake, certificate, chip and encryptor.
Each link of that chain has companies that would be paid for the fix (CHAINS below). This script asks X two things:

  --crowd     the cashtags carried by posts about post-quantum cryptography since SINCE (the newest posts and
              the most viewed): which stocks the talk already names
  --names     for every candidate, English posts that carry its cashtag or name together with a quantum word:
              posts a day in November up to the 29th (before the lattice papers of 11-30 and the advisory of 12-02) against
              posts a day since SINCE,
              and the most-viewed post of each
  --routes    for every place the migration can go (ROUTES: the lattice standards, the hash-based and code-based
              alternatives, running old and new together, the new certificate system, quantum key distribution,
              being able to swap again), English posts a day in November against posts a day since SINCE,
              the cashtags those posts carry, and the most-viewed post of each
  --read Q    the most-viewed posts for any query since SINCE, to read what is being said

Counting: the newest posts are paged until PAGES pages (about 20 posts each). When a period fills the pages, the
rate is the posts found divided by the time they span; otherwise the posts divided by the whole period.
Posts are kept in cache/x_pqc_chain.csv (--names), cache/x_pqc_crowd.csv (--crowd) and cache/x_pqc_routes.csv (--routes);
the table of --names also goes to cache/x_pqc_names.csv, which pqc_value.py reads.

Usage: python draft/x_pqc_chain.py --crowd | --names | --routes | --read "QUERY" [--since 2026-12-02] [--pages 5]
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
BASE = ("2026-11-01", "2026-11-30")                                # before the lattice papers of 11-30 and the advisory of 12-02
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
# where the migration can go -> the words that name it on X (Kyber and Dilithium are also names of crypto tokens,
# so they count only next to a word about cryptography)
ROUTES = {
    "ML-KEM (lattice, key exchange)": '"ML-KEM" OR MLKEM OR "FIPS 203" OR (Kyber (KEM OR NIST OR lattice OR "post-quantum" OR PQC))',
    "ML-DSA (lattice, signature)": '"ML-DSA" OR MLDSA OR "FIPS 204" OR (Dilithium (signature OR signatures OR NIST OR lattice OR "post-quantum" OR PQC))',
    "FN-DSA / Falcon (lattice, small signature)": '"FN-DSA" OR "FIPS 206" OR "Falcon-512" OR "Falcon signature" OR "Falcon signatures"',
    "SLH-DSA / SPHINCS+ (hash, signature)": '"SLH-DSA" OR SPHINCS OR "FIPS 205"',
    "LMS / XMSS (hash, signature that counts its uses)": 'XMSS OR "LMS signature" OR "LMS signatures" OR "LMS/XMSS" OR "stateful hash"',
    "HQC (code, key exchange)": 'HQC (quantum OR cryptography OR KEM OR NIST OR lattice OR "ML-KEM")',
    "Classic McEliece (code, key exchange)": 'McEliece',
    "larger old keys (P-384, RSA-3072)": '"P-384" OR secp384r1 OR "P-521" OR "RSA-3072" OR "RSA 3072" OR "RSA-4096"',
    "FrodoKEM (plain lattice, key exchange)": 'FrodoKEM OR "Frodo KEM"',
    "old and new together (hybrid)": 'X25519MLKEM768 OR (hybrid ("post-quantum" OR PQC OR "ML-KEM" OR "key exchange" OR "quantum-safe"))',
    "Merkle Tree Certificates": '"Merkle Tree Certificates" OR "Merkle Tree Certificate" OR "Merkle tree certs"',
    "quantum key distribution": 'QKD OR "quantum key distribution"',
    "shared secret keys instead": '("pre-shared key" OR "pre-shared keys" OR "symmetric key agreement" OR "symmetric keys") (quantum OR PQC)',
    "able to swap again (crypto-agility)": '"crypto agility" OR "crypto-agility" OR "cryptographic agility" OR "crypto-agile" OR "cryptoagility"',
    "doubt about lattices": '(lattice OR lattices) (broken OR break OR breaks OR attack OR cryptanalysis OR weakness OR weakened) (quantum OR "ML-KEM" OR Kyber OR PQC OR cryptography)',
}


def search(query, start, end, pages, kind="Latest"):
    key, cursor, out, capped = os.environ["TWITTERAPI_IO_SECRET"], "", [], False
    for page in range(pages):
        data, tweets = {}, []
        for attempt in range(4):                                   # the search sometimes comes back empty; ask again before believing it
            try:
                data = requests.get(API, headers={"X-API-Key": key}, params={"query": f"{query} since:{start} until:{end}", "queryType": kind, "cursor": cursor}, timeout=60).json()
                tweets = data.get("tweets", [])
                if tweets or (page > 0 and attempt >= 2):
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
    t.drop(columns="top").assign(since=since, until=until).to_csv(os.path.join(HERE, "cache", "x_pqc_names.csv"), index=False)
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


def one_route(args):
    route, words, since, until, pages = args
    query = f"({words}) lang:en"
    before, before_capped = search(query, *BASE, pages)
    after, after_capped = search(query, since, until, pages)
    tags = pd.Series([tag.upper() for text in after.text for tag in set(re.findall(r"\$[A-Za-z]{1,5}\b", text))]).value_counts()
    best = after.sort_values("views", ascending=False).head(1)
    row = dict(route=route, before=len(before), before_day=per_day(before, before_capped, *BASE), after=len(after), after_day=per_day(after, after_capped, since, until),
               after_views=int(after.views.sum()), capped=("b" if before_capped else "") + ("a" if after_capped else ""),
               tags=" ".join(f"{tag[1:]} {count}" for tag, count in tags.head(8).items()),
               top=(f"@{best.user.iloc[0]} ({int(best.views.iloc[0]):,} views): {best.text.iloc[0][:260]}" if len(best) else ""))
    return row, pd.concat([before.assign(route=route, period="before"), after.assign(route=route, period="after")])


def routes(since, until, pages):
    with ThreadPoolExecutor(6) as pool:
        done = list(pool.map(one_route, [(route, words, since, until, pages) for route, words in ROUTES.items()]))
    pd.concat([d[1] for d in done]).to_csv(os.path.join(HERE, "cache", "x_pqc_routes.csv"), index=False)
    t = pd.DataFrame([d[0] for d in done])
    t["times"] = t.after_day / t.before_day.where(t.before_day > 0)
    pd.set_option("display.width", 320, "display.max_colwidth", 120, "display.float_format", "{:.1f}".format)
    print(f"posts that name each place the migration can go: a day in November, a day since {since}, how many times more, and the cashtags they carry since {since}")
    print(t[["route", "before", "before_day", "after", "after_day", "times", "after_views", "capped", "tags"]].to_string(index=False))
    print("\nthe most-viewed post of each since", since)
    for r in t.itertuples():
        if r.top:
            print(f"  {r.route[:34]:34} {r.top}")


def read(query, since, until, pages):
    posts, _ = search(f"{query} lang:en", since, until, pages, kind="Top")
    print(len(posts), "posts for", query)
    for p in posts.sort_values("views", ascending=False).head(30).itertuples():
        print(f"  {p.created:%m-%d %H:%M} @{p.user} ({p.views:,} views, {p.likes} likes): {p.text[:400]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--crowd", action="store_true")
    parser.add_argument("--names", action="store_true")
    parser.add_argument("--routes", action="store_true")
    parser.add_argument("--read")
    parser.add_argument("--since", default="2026-12-02")
    parser.add_argument("--until", default=(pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
    parser.add_argument("--pages", type=int, default=5)
    args = parser.parse_args()
    if args.crowd:
        crowd(args.since, args.until, args.pages)
    if args.names:
        names(args.since, args.until, args.pages)
    if args.routes:
        routes(args.since, args.until, args.pages)
    if args.read:
        read(args.read, args.since, args.until, args.pages)


if __name__ == "__main__":
    main()
