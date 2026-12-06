"""Build the page on candidates for the three one-name slots (draft/research/slot_candidates.html).

The rows come from cache/slot_candidates.json (slot_candidates.py) and the funds from research/slot_etfs.json.
The line-ups in PICKS are a reading of those rows, written by hand; everything else on the page is printed from the data.

Usage: python draft/report_slot_candidates.py
"""
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "research", "slot_candidates.html")
WHY = {"not in fractions at Webull Japan": "日本の Webull で買えない", "small": "時価総額が100億ドル未満", "short history": "上場して日が浅い",
       "falls with security": "セキュリティと一緒に下げる", "fell in most sell-offs": "過去の下落の半分より多くで下げた",
       "stretched": "割高（PSR の順位が80以上）", "sales or profit not growing": "売上が減っているか、営業赤字",
       "price series broken": "株価の系列に切れ目がある", "books in another currency": "決算が米ドルでなく、比べられない"}
ORDER = ["defense", "restaurants", "drinks"]
RULE = {}

CSS = """
/* layout: one reading column; findings and the proposed line-ups first, then one chapter per slot: the funds, the routes, the names that pass, the near misses, and the full list folded away */
:root {
  --bg: #f6f7f9; --surface: #ffffff; --fg: #171a1f; --muted: #5d6470; --line: #dde1e7;
  --accent: #257de0; --warn-bg: #fff1d6; --warn-line: #f2a600; --good: #008a17; --weak: #ec4647;
  --s1: #257de0; --s2: #f47230; --s3: #00b894; --other: #9aa1ad;
  --font-body: "Noto Sans JP", "Hiragino Kaku Gothic ProN", "Yu Gothic", system-ui, sans-serif;
  --font-head: "Zen Kaku Gothic New", "Noto Sans JP", "Hiragino Kaku Gothic ProN", sans-serif;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #14161a; --surface: #1c1f25; --fg: #eceef1; --muted: #9aa1ad; --line: #30353e;
  --accent: #338ced; --warn-bg: #3a2f14; --warn-line: #d28e05; --good: #0aac23; --weak: #eb6263;
  --s1: #338ced; --s2: #e76624; --s3: #00a888; --other: #6b7280; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #14161a; --surface: #1c1f25; --fg: #eceef1; --muted: #9aa1ad; --line: #30353e;
  --accent: #338ced; --warn-bg: #3a2f14; --warn-line: #d28e05; --good: #0aac23; --weak: #eb6263;
  --s1: #338ced; --s2: #e76624; --s3: #00a888; --other: #6b7280; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font-family: var(--font-body); font-size: 15px; line-height: 1.75;
       padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); padding-block: 28px 64px }
main { max-width: 900px; margin: 0 auto; display: flex; flex-direction: column; gap: 40px }
header .date { color: var(--muted); font-size: 13px; letter-spacing: .04em }
h1 { font-family: var(--font-head); font-size: 28px; line-height: 1.35; margin: 4px 0 8px; text-wrap: balance }
h2 { font-family: var(--font-head); font-size: 21px; line-height: 1.4; margin: 0 0 4px; text-wrap: balance }
h3 { font-size: 15px; margin: 22px 0 6px }
p { margin: 0 0 10px; max-width: 43em }
section { min-width: 0 }
.lead { font-size: 16px }
.sub { color: var(--muted); margin-bottom: 12px }
.note { color: var(--muted); font-size: 13px; max-width: 46em; margin-top: 10px }
.box { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 16px 20px }
ol, ul { margin: 0 0 8px; padding-left: 1.3em; display: flex; flex-direction: column; gap: 6px }
.scroll { overflow-x: auto }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; font-variant-numeric: tabular-nums }
th, td { text-align: left; padding: 6px 9px; border-bottom: 1px solid var(--line); vertical-align: top; white-space: nowrap }
td.wrap, th.wrap { white-space: normal; min-width: 11em }
th.n, td.n { text-align: right }
thead th { color: var(--muted); font-weight: 500; font-size: 12px; border-bottom: 1px solid var(--muted); white-space: normal; vertical-align: bottom }
thead th.n { white-space: nowrap }
td:first-child { font-weight: 700 }
td small, th small { display: block; color: var(--muted); font-size: 12px; font-weight: 400; line-height: 1.45; white-space: normal }
a { color: var(--accent) }
.yes { color: var(--good); font-weight: 700 }
.no { color: var(--muted) }
.pick { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-top: 10px }
.pick > div { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px }
.pick h3 { margin: 0 0 2px; font-size: 16px }
.pick .now { color: var(--muted); font-size: 13px }
.pick .names { font-size: 18px; font-weight: 700; margin: 6px 0 4px; font-variant-numeric: tabular-nums }
.pick p { font-size: 13.5px; margin: 0 }
details { margin-top: 14px }
summary { cursor: pointer; color: var(--accent); font-size: 14px }
.chart { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 12px 12px 6px; position: relative }
.chart .scroll svg { display: block; width: 100%; min-width: 640px; height: auto }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 13px; margin: 0 0 6px 4px }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend svg { width: 14px; height: 14px; flex: none }
svg text { font-family: var(--font-body); fill: var(--muted); font-size: 12px }
svg text.name { fill: var(--fg); font-weight: 500 }
svg .grid { stroke: var(--line); stroke-width: 1 }
svg .rule { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 4 4 }
svg .zone { fill: var(--accent); opacity: .08 }
svg .m { stroke: var(--surface); stroke-width: 2 }
svg .m.s1 { fill: var(--s1) } svg .m.s2 { fill: var(--s2) } svg .m.s3 { fill: var(--s3) } svg .m.other { fill: var(--other) }
svg .pt { cursor: default; outline: none }
svg .pt:hover .m, svg .pt:focus .m { stroke: var(--fg) }
.tip { position: absolute; pointer-events: none; background: var(--fg); color: var(--bg); font-size: 12.5px; line-height: 1.5; padding: 6px 10px; border-radius: 6px; max-width: 240px; z-index: 2; display: none }
.tip b { font-size: 13.5px }
.kind { display: inline-block; font-size: 12px; font-weight: 700; letter-spacing: .04em; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 0 9px; margin-right: 6px }
.verdict { border-left: 3px solid var(--accent); padding: 2px 0 2px 14px; margin: 14px 0 }
.src { font-size: 13px; color: var(--muted) }
.src li { overflow-wrap: anywhere }
"""

# The reading of the rows (2026-12-05): which names would share each slot in turns, and why. Written by hand from the tables this
# script prints; the numbers quoted here are the ones in cache/slot_candidates.json on that day.
PICKS = {
    "defense": dict(names=["NOC", "LHX", "LDOS", "HII"],
                    why="路線を4つに分けられます：爆撃機・ミサイル・宇宙（NOC）、電子・通信・対ドローン（LHX）、IT・サイバーの作業（LDOS）、艦艇（HII）。"
                        "4銘柄とも高値から −24〜−31%、PSR の順位は 25〜62。ESLT も条件は満たしますが、PER 51 でイスラエルの会社なので控えにしました。"),
    "restaurants": dict(names=["MCD", "CASY"],
                        why="レストランの中に、MCD に並ぶ銘柄は見つかりませんでした。増やすならコンビニの CASY（7回の下落のうち4回で上昇、売上 +14%）。"
                            "ただし PER 35・PSR の順位 71 と安くはなく、レストランでもありません。<b>MCD だけのまま</b>も十分ありえます。"),
    "drinks": dict(names=["PEP", "HSY", "KDP", "KR"],
                   why="HSY は PER 15・PSR の順位 29 で高値から −24%。KDP は順位 4 ですが、売上 +43% は買収の分で、2027年初めに会社を2つに分ける予定です。"
                       "KR は食品スーパーで営業利益率が 1.4% と薄い。KO は下げに強いものの、いまは順位 98 で割高です。"),
}
FOUND = [
    "候補は<b>のべ160銘柄</b>（防衛64、レストラン33、飲料・食品63）。7つの条件を全部満たしたのは、防衛5、レストラン2、飲料・食品5 です。",
    "<b>防衛：</b>NOC のほかに LHX・LDOS・HII・ESLT が通過。LMT・GD・CACI は「割高」の1点だけで外れました。",
    "<b>サイバーとドローンの狭間に割安はあるか → あります。</b>LHX（電子・通信・対ドローン。PER 22、PSR の順位 39、高値から −29%）と "
    "LDOS（IT・サイバーの作業。PER 12、順位 25、高値から −29%）。どちらも、セキュリティが下げた日は平均 −0.4% で踏みとどまっています。",
    "<b>ドローンの銘柄は1月の高値から7〜9割安</b>（AVAV −74%、KTOS −76%、RCAT −86%）で、PSR の順位は2年でいちばん安い水準です。"
    "ただし赤字か PER が3桁で、セキュリティが下げた日に −2〜−4% 下げます。安くはなったが、逃げ先にはなりません。",
    "同じ IT・サイバーの作業でも、CACI・SAIC・BAH は1年の高値（順位 77〜100）。LDOS だけが取り残されています。",
    "大手の LMT・GD・RTX は高値から −5〜−9% で、順位 80〜88 と割高の側。NOC・HII・LHX は3月2日の高値から −24〜−31% です。",
    "<b>レストラン：</b>分野ごとセキュリティと一緒に下げます（ファンドの PEJ −1.5%、XLY −1.7%）。通過は MCD とコンビニの CASY だけ。YUM は下落局面に弱く（7回中2回）、あと1つで外れました。",
    "<b>飲料・食品：</b>PEP のほかに HSY・KDP・KR・CASY が通過。KO・MO・SJM は「割高」だけで外れました（順位 98〜100）。",
    "<b>ファンドを買う手は合いません。</b>日本の Webull で端株で買えるのは ITA・XLY・XLP・KXI の4本。ITA は民間機が大きく（GE 21%、RTX 17%、BA 7%）、7回の下落で上げたのは1回。"
    "XLP は下げに強い（−0.2%）ものの、上位の WMT・COST・PG・KO がそろって割高です。",
]
ROUTE_NOTE = {
    "defense": {
        "作る側（機体・ミサイル・艦艇）": "LMT・GD・RTX は高値圏で割高（順位 80〜88）。NOC と HII は3月の高値から2〜3割安。",
        "電子・センサー・通信": "自分の2年の中で安い銘柄が多い（DRS・BWXT・CW）が、セキュリティと一緒に下げる。LHX だけ別。",
        "IT・サイバーの作業": "CACI・SAIC・BAH は1年の高値。LDOS だけ PER 12 で取り残されている。",
        "ドローン・新技術": "1月の高値から7〜9割安。赤字か PER 3桁で、下げの日は −2〜−4%。通過は ESLT だけ。",
        "宇宙": "赤字の小型が中心。下げの日は −3% を超える。",
        "民間の航空機と部品": "景気と一緒に動く。逃げ先という枠の役目には合わない。",
        "銃": "どれも小さい（時価総額 12億ドル以下）。",
    },
    "restaurants": {
        "ファストフード": "MCD だけ通過。YUM は下落局面に弱く、あと1つ。",
        "コーヒー・茶": "SBUX は割高（順位 95）で、下げの日は −1.1%。",
        "席で食べる店": "景気と一緒に動く。順位の真ん中が 89 で割高。",
        "配達・卸・売店": "コンビニの CASY が通過。SYY は割高。",
    },
    "drinks": {
        "飲料（酒以外）": "PEP と KDP が通過。KO は「割高」（順位 98）だけで外れた。",
        "酒": "売上が減っている会社が多い。",
        "食品": "安い（PER の真ん中 15、高値から −25%）が、売上が減っている会社が多い。通過は HSY。",
        "卸・食品スーパー": "KR と CASY が通過。",
        "日用品・小売・たばこ": "下げには強いが、ほぼ全部が割高（順位の真ん中 88）。",
    },
}
OPEN = [
    "ファンドの中身は、ITA 以外は上位25銘柄までしか読めていません。下位の小さな銘柄は漏れていますが、時価総額100億ドルの条件でどのみち外れます。",
    "「クラウドが下げた日」は相場全体の下げを含みます。暗号が破られてクラウドだけが売られる、という局面は過去に無く、その場面の値動きは測れていません。",
    "PER は直近4四半期の純利益そのままで、一時的な損益を含みます（YUM 13、KR 39、KDP 29 など）。",
    "LDOS が安いままになる可能性は消せません。売上の伸びは +3% で、同業の CACI（+10%）より鈍いままです。",
    "LHX の「2028年のフリーキャッシュフロー目標を35億ドルから30億ドルに下げた」は、決算説明会の要約1本でしか確かめられていません。",
    "ドローン株が下げた理由は、報道では「上がりすぎの修正」「利益が出ていない」と個別の契約の問題で、まとまった説明は見つかっていません。",
    "外国の会社（KOF・FMX・ABEV・CCEP・DEO・NOMD）は決算が米ドルでないため、時価総額・PER・PSR を出していません。"
    "EMBJ は株価の系列に切れ目（11/17 に1日で −76%。預託証券の比率変更とみられます）があり、判定から外しました。",
    "SHLD・FLY・CHA は、日本の Webull では同じコードが別の会社（Sears Holdings、Fly Leasing、China Telecom）を指していたので、見つからない扱いにしました。MOG.A と BF.B はコードが見つかりませんでした。",
    "条件の線引き（−0.7%、順位80、100億ドル、半分以上で上昇）は私が置いたものです。線を動かすと、通過する銘柄は変わります。",
]

# The chart of the defense names: three routes carry a color and a shape, the rest are grey (a scatter compares every pair of
# colors, and only the first three of the palette pass that check in both themes: validate_palette.js --pairs all).
SERIES = {"IT・サイバーの作業": "s1", "電子・センサー・通信": "s2", "ドローン・新技術": "s3"}
NAMED = ["NOC", "LHX", "LDOS", "HII", "ESLT", "LMT", "GD", "RTX", "CACI", "SAIC", "BAH", "DRS", "CW", "TDY", "BWXT", "MRCY", "AVAV", "KTOS", "PLTR", "AXON",
         "RCAT", "ONDS", "VSAT", "KRMN", "TXT", "BA", "GE", "RKLB", "KBR", "PSN"]
# The names between the two routes that the page comments on, in the order shown.
BETWEEN = {
    "LDOS": "売上の伸びが +3% と鈍く、6月に格下げ。7〜9月は売上 +4%、利益の見通しは上げた。安さの理由は「伸びの鈍さ」。",
    "BAH": "3か月で +41% 上げて1年の高値。ただし売上は −6%（民間の省庁向けが減少）。",
    "CACI": "1年の高値。順位 99.8 で、自分の2年の中でいちばん割高。",
    "SAIC": "1年で +71%、1年の高値。順位 99.8。",
    "LHX": "対ドローン（VAMPIRE）・電子戦・通信。ミサイル部門の上場を2027年半ばに延期。3月の高値から −29%。",
    "DRS": "対ドローンの競技で1位、受注残は最高。順位 7 と安いが、時価総額 95億ドルで線に届かず、下げの日は −1.2%。",
    "CW": "7月の高値から −41%。順位 23 だが PER 31、下げの日は −0.8%。",
    "BWXT": "原子力（艦艇の炉）。4月の高値から −45%、順位 7。PER 32。",
    "TDY": "高値圏（−3%）で順位 85。割高の側。",
    "MRCY": "営業利益率 2.5% で純損失。下げの日は −1.4%。",
    "ESLT": "イスラエル。ドローン・電子戦・指揮通信。条件は満たすが PER 51。",
    "AVAV": "1月の高値から −74%。営業赤字。3月に決算と契約の喪失で急落。",
    "KTOS": "1月の高値から −76%。PER 264。",
    "AXON": "8月の高値から −43%。PER 116。防衛の候補の中で、セキュリティ株との連動がいちばん強い（0.6）。",
    "PLTR": "PER 117、PSR 63。セキュリティが下げた日は −3.7%。値動きはソフトウェア株に近い。",
}


def scatter(stocks, rule):
    """Defense names: how dear (x, the PSR's rank) against how they did on the security basket's bad days (y)."""
    W, H, L, R, T, B = 760, 500, 58, 14, 14, 48
    lo, hi = -4.0, 0.4
    px = lambda v: L + (W - L - R) * v / 100
    py = lambda v: T + (H - T - B) * (hi - v) / (hi - lo)
    pts = [r for r in stocks if r.get("rank") is not None and r.get("bad") is not None and not r.get("price_break")]
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="防衛の候補の散布図。横は PSR の順位、縦はセキュリティが下げた日の平均。">']
    out.append(f'<rect class="zone" x="{px(0):.1f}" y="{py(hi):.1f}" width="{px(rule["rank"]) - px(0):.1f}" height="{py(rule["bad"]) - py(hi):.1f}"/>')
    for v in (0, -1, -2, -3, -4):
        out.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{py(v):.1f}" y2="{py(v):.1f}"/><text x="{L - 8}" y="{py(v) + 4:.1f}" text-anchor="end">{v:+d}%</text>'.replace("+0%", "0%"))
    for v in (0, 20, 40, 60, 80, 100):
        out.append(f'<text x="{px(v):.1f}" y="{H - B + 18}" text-anchor="middle">{v}</text>')
    out.append(f'<line class="rule" x1="{px(rule["rank"]):.1f}" x2="{px(rule["rank"]):.1f}" y1="{T}" y2="{H - B}"/>')
    out.append(f'<line class="rule" x1="{L}" x2="{W - R}" y1="{py(rule["bad"]):.1f}" y2="{py(rule["bad"]):.1f}"/>')
    out.append(f'<text x="{px(0) + 8:.1f}" y="{py(hi) + 16:.1f}">条件を満たす範囲（割高でなく、下げにも強い）</text>')
    out.append(f'<text x="{px(rule["rank"]) + 6:.1f}" y="{H - B - 8}">ここから右は割高</text>')
    out.append(f'<text x="{(L + W - R) / 2:.1f}" y="{H - 8}" text-anchor="middle">PSR の順位（その銘柄の2年の中で。左ほど割安）</text>')
    out.append(f'<text transform="translate(14 {(T + H - B) / 2:.1f}) rotate(-90)" text-anchor="middle">セキュリティが2%以上下げた日の平均（上ほど強い）</text>')

    boxes = [(px(r["rank"]) - 7, py(r["bad"]) - 7, px(r["rank"]) + 7, py(r["bad"]) + 7) for r in pts]
    hit = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    labels, marks = [], []
    order = sorted(pts, key=lambda r: (r["symbol"] not in NAMED, NAMED.index(r["symbol"]) if r["symbol"] in NAMED else 0))
    for r in sorted(pts, key=lambda r: r.get("route") in SERIES):                       # grey first, the three routes on top
        x, y, cls = px(r["rank"]), py(r["bad"]), SERIES.get(r.get("route"), "other")
        shape = {"s1": f'<circle class="m s1" cx="{x:.1f}" cy="{y:.1f}" r="6.5"/>',
                 "s2": f'<rect class="m s2" x="{x - 5.5:.1f}" y="{y - 5.5:.1f}" width="11" height="11" rx="1.5"/>',
                 "s3": f'<path class="m s3" d="M{x:.1f} {y - 7.5:.1f} L{x + 7:.1f} {y + 5.5:.1f} L{x - 7:.1f} {y + 5.5:.1f} Z"/>',
                 "other": f'<circle class="m other" cx="{x:.1f}" cy="{y:.1f}" r="4.5"/>'}[cls]
        tip = "|".join([r["symbol"], (r.get("name") or "").title(), r.get("route") or "", f"PSR の順位 {num(r.get('rank'), 0)} ／ PER {num(r.get('per'), 0)}",
                        f"セキュリティが下げた日 {num(r.get('bad'), 1, True, '%')}", f"高値から {num(r.get('off_high'), 0, True, '%')} ／ 時価総額 {cap(r.get('cap'))}"])
        marks.append(f'<g class="pt" tabindex="0" data-tip="{e(tip)}"><circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="transparent"/>{shape}</g>')
    for r in order:
        if r["symbol"] not in NAMED:
            continue
        x, y, w = px(r["rank"]), py(r["bad"]), 7.6 * len(r["symbol"]) + 2
        own = (x - 7, y - 7, x + 7, y + 7)
        near = [(x + 10, y + 4, "start"), (x - 10, y + 4, "end"), (x, y - 11, "middle"), (x, y + 20, "middle"),
                (x + 8, y - 8, "start"), (x + 8, y + 17, "start"), (x - 8, y - 8, "end"), (x - 8, y + 17, "end")]
        far = [(x + dx, y + dy, "start" if dx > 0 else "end") for dy in (-18, 26, -32, 40) for dx in (22, -22)]     # these get a thin line back to the mark
        for i, (bx, by, anchor) in enumerate(near + far):
            x0 = bx if anchor == "start" else bx - w if anchor == "end" else bx - w / 2
            box = (x0, by - 11, x0 + w, by + 3)
            if box[0] < L or box[2] > W - R or box[1] < T or box[3] > H - B:
                continue
            if any(hit(box, b) for b in boxes if b != own) or any(hit(box, b) for b in labels):
                continue
            labels.append(box)
            if i >= len(near):
                out.append(f'<line class="grid" style="stroke:var(--muted)" x1="{x:.1f}" y1="{y:.1f}" x2="{bx + (-3 if anchor == "start" else 3):.1f}" y2="{by - 4:.1f}"/>')
            out.append(f'<text class="name" x="{bx:.1f}" y="{by:.1f}" text-anchor="{anchor}">{e(r["symbol"])}</text>')
            break
        else:
            print("no room for the label of", r["symbol"])
    out.extend(marks)
    out.append("</svg>")
    key = ('<div class="legend">'
           '<span><svg viewBox="0 0 14 14"><circle class="m s1" cx="7" cy="7" r="5.5"/></svg>IT・サイバーの作業</span>'
           '<span><svg viewBox="0 0 14 14"><rect class="m s2" x="2" y="2" width="10" height="10" rx="1.5"/></svg>電子・センサー・通信</span>'
           '<span><svg viewBox="0 0 14 14"><path class="m s3" d="M7 1 L13 12 L1 12 Z"/></svg>ドローン・新技術</span>'
           '<span><svg viewBox="0 0 14 14"><circle class="m other" cx="7" cy="7" r="4"/></svg>そのほか（作る側・宇宙・民間機・銃）</span></div>')
    return f'<div class="chart">{key}<div class="scroll">{"".join(out)}</div><div class="tip" id="tip"></div></div>'


def between(stocks):
    by = {r["symbol"]: r for r in stocks}
    head = ("<th>銘柄</th><th class=wrap>路線</th><th class=n>時価総額</th><th class=n>PER</th><th class=n>PSR の<br>順位</th><th class=n>高値<br>から</th>"
            "<th class=n>セキュリティが<br>下げた日</th><th class=n>過去の下落<small>上げた回数</small></th><th class=wrap>ひとこと</th>")
    body = []
    for sym, text in BETWEEN.items():
        r = by[sym]
        body.append(f"<tr><td>{e(sym)}<small>{e((r.get('name') or '').title())}</small></td><td class=wrap>{e(r.get('route') or '')}</td><td class=n>{cap(r.get('cap'))}</td>"
                    f"<td class=n>{num(r.get('per'), 0)}</td><td class=n>{num(r.get('rank'), 0)}</td><td class=n>{num(r.get('off_high'), 0, True, '%')}</td>"
                    f"<td class=n>{num(r.get('bad'), 1, True, '%')}</td><td class=n>{times(r)}</td><td class=wrap>{e(text)}</td></tr>")
    return f"<div class=scroll><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


TIP = """<script>(function(){
  var tip=document.getElementById("tip"); if(!tip) return; var box=tip.parentNode;
  function show(g,ev){
    var p=g.getAttribute("data-tip").split("|"); tip.textContent="";
    var b=document.createElement("b"); b.textContent=p[0]; tip.appendChild(b);
    if(p[1]){ tip.appendChild(document.createTextNode(" "+p[1])); }
    for(var i=2;i<p.length;i++){ if(!p[i]) continue; tip.appendChild(document.createElement("br")); tip.appendChild(document.createTextNode(p[i])); }
    tip.style.display="block";
    var r=box.getBoundingClientRect(), m=g.getBoundingClientRect();
    var x=m.left+m.width/2-r.left, y=m.top-r.top;
    var w=tip.offsetWidth, h=tip.offsetHeight;
    tip.style.left=Math.max(4,Math.min(r.width-w-4,x-w/2))+"px";
    tip.style.top=(y-h-6<0?y+m.height+6:y-h-6)+"px";
  }
  function hide(){ tip.style.display="none"; }
  box.querySelectorAll(".pt").forEach(function(g){
    g.addEventListener("pointerenter",function(ev){show(g,ev);}); g.addEventListener("pointerleave",hide);
    g.addEventListener("focus",function(ev){show(g,ev);}); g.addEventListener("blur",hide);
    g.addEventListener("click",function(ev){show(g,ev); ev.stopPropagation();});
  });
  document.addEventListener("click",hide);
})();</script>"""


def e(text):
    return html.escape(str(text))


def num(v, digits=1, plus=False, unit=""):
    if v is None:
        return "—"
    text = f"{v:+.{digits}f}" if plus else f"{v:.{digits}f}"
    if float(text) == 0:
        text = f"{0:.{digits}f}"
    return text.replace("-", "−") + unit


def times(r):
    """'4/7': the sell-offs it rose in, of those it was there for."""
    return f"{int(r['rose'])}/{int(r['seen'])}" if r.get("seen") else "—"


def cap(v):
    if v is None:
        return "—"
    return f"{v / 10:,.0f}兆ドル" if v >= 10000 else f"{v * 10:,.0f}億ドル"


def stock_table(rows, why=False):
    head = ("<th>銘柄</th><th class=wrap>路線</th><th class=n>時価総額</th><th class=n>入っている<br>ファンド</th><th class=n>セキュリティが<br>下げた日</th><th class=n>クラウドが<br>下げた日</th>"
            "<th class=n>過去の下落<small>上げた回数・平均</small></th><th class=n>PER</th><th class=n>PSR の<br>順位</th><th class=n>高値<br>から</th><th class=n>売上の<br>伸び</th><th class=n>配当</th>"
            + ("<th class=wrap>外れた理由</th>" if why else ""))
    body = []
    for r in rows:
        reasons = "、".join(WHY.get(x, x) for x in (r["verdict"] or "").split("; ")) if why else ""
        body.append(
            f"<tr><td>{e(r['symbol'])}<small>{e((r.get('name') or '').title())}</small></td><td class=wrap>{e(r.get('route') or '')}</td><td class=n>{cap(r.get('cap'))}</td>"
            f"<td class=n>{r['funds']}</td><td class=n>{num(r.get('bad'), 1, True, '%')}</td><td class=n>{num(r.get('cloud_bad'), 1, True, '%')}</td>"
            f"<td class=n>{times(r)}<small>{num(r.get('w_avg'), 0, True, '%')}</small></td>"
            f"<td class=n>{num(r.get('per'), 0)}</td><td class=n>{num(r.get('rank'), 0)}</td><td class=n>{num(r.get('off_high'), 0, True, '%')}</td>"
            f"<td class=n>{num(r.get('growth'), 0, True, '%')}</td><td class=n>{num(r.get('dividend'), 1, False, '%')}</td>"
            + (f"<td class=wrap>{e(reasons)}</td>" if why else "") + "</tr>")
    return f"<div class=scroll><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def median(values):
    v = sorted(x for x in values if x is not None)
    return None if not v else (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2)


GAP = """<h3 id="gap">サイバーとドローンの狭間に、割安なものはあるか</h3>
<p>防衛の中には、政府の IT やサイバーの作業を請ける会社（サイバー寄り）と、ドローンや新しい技術の会社（ドローン寄り）があり、その間に、電子機器・センサー・通信・対ドローンの会社があります。
図は、横に割安さ（PSR の順位）、縦にセキュリティが下げた日の強さを取ったものです。左上の色のついた範囲が「割高でなく、下げにも強い」です。</p>
{chart}
<p class="note">印に触れると数字が出ます。上場して2年たっていない銘柄（HONA・ARXS・SPCX など）は順位が出せないので、図にありません。小さい画面では横に動かせます。</p>
<p><span class="kind">事実</span></p>
<ul>
  <li><b>両端は正反対に動いています。</b>IT・サイバーの作業は、2月11日の急落（LDOS −11%、SAIC −16%、BAH −11%、CACI −9%）のあと戻し、CACI・SAIC・BAH は1年の高値です。ドローンは1月の高値から7〜9割下げました。</li>
  <li><b>予算はドローンに付いています。</b>2027年度の国防予算の要求は、ドローンと対ドローンに 700〜750億ドル（自律型兵器の部門は前年の 2.3億ドルから 546億ドル）、サイバーに 205億ドル（前年 151億ドル）です。それでもドローン株は下げました。</li>
  <li><b>狭間で条件を満たすのは LHX。</b>IT・サイバーの作業の側では LDOS。どちらも高値から −29% で、セキュリティが下げた日は平均 −0.4% です。</li>
  <li>狭間のほかの銘柄（DRS・CW・BWXT）は、自分の2年の中では安い（順位 7〜23）ものの、セキュリティが下げた日に −0.8〜−1.2% 下げ、7回の下落のうち上げたのは2〜3回です。</li>
</ul>
{table}
<p style="margin-top:14px"><span class="kind">読み（ここからは解釈）</span></p>
<div class="verdict">
  <p><b>「安い理由」が、値段の付きすぎの修正ではなく、伸びの鈍さや会社の事情にある銘柄が狙い目です。</b>
  LDOS は売上の伸びが鈍いこと、LHX はミサイル部門の上場延期が理由で、どちらも受注が消えたわけではありません。</p>
  <p>ドローンは、予算が付いても株価が下げた例です。期待が先に乗りすぎると、実需が来ても上がらない。セキュリティ株の総論（実需だけでは PSR を説明できない）と同じ形です。</p>
  <p>ウクライナや中東の分は、LMT・GD・RTX にはまだ乗っていて（高値から −5〜−9%、順位 80〜88）、NOC・HII・LHX からは3月の高値のあとにはげています。</p>
</div>"""


def chapter(key, spec, rows):
    stocks = [r for r in rows if r["sector"] == key and r["kind"] == "stock"]
    funds = {r["symbol"]: r for r in rows if r["sector"] == key and r["kind"] == "fund"}
    passed = sorted([r for r in stocks if r["verdict"] == "pass"], key=lambda r: -(r.get("score") or 0))
    near = sorted([r for r in stocks if r["verdict"] != "pass" and len(r["verdict"].split("; ")) == 1 and "Webull" not in r["verdict"]], key=lambda r: -(r.get("score") or 0))
    rest = sorted([r for r in stocks if r not in passed and r not in near], key=lambda r: -(r.get("cap") or 0))
    out = [f"<section><h2>{e(spec['label'])}の枠（いまは {e(spec['slot'])} だけ）</h2>"]
    out.append(f"<p class=sub>ファンド {len(spec['etfs'])}本の中身と業種の一覧から、{len(stocks)}銘柄を候補にしました。条件を全部満たしたのは {len(passed)}銘柄です。</p>")

    out.append("<h3>この分野のファンド</h3><div class=scroll><table><thead><tr><th>ファンド</th><th class=n>資産</th><th class=n>銘柄数</th><th class=n>手数料</th><th>日本の Webull</th>"
               "<th class=n>セキュリティが<br>下げた日</th><th class=n>過去の下落<small>上げた回数・平均</small></th><th class=wrap>中身</th></tr></thead><tbody>")
    for sym, f in spec["etfs"].items():
        r = funds.get(sym, {})
        buy = "<span class=yes>買える</span>" if r.get("status") == "OC" and r.get("fractions") else "<span class=no>買えない</span>"
        top = "、".join(f"{s} {w:.0f}%" for s, w in sorted(f["holdings"].items(), key=lambda x: -x[1])[:4])
        note = "。".join(x for x in [f.get("note"), ("米国外：" + f["foreign"]) if f.get("foreign") else None] if x)
        out.append(f"<tr><td>{e(sym)}<small>{e(f['name'])}</small></td><td class=n>{e(f['assets'])}</td><td class=n>{f['count']}</td><td class=n>{num(f.get('fee'), 2, False, '%')}</td><td>{buy}</td>"
                   f"<td class=n>{num(r.get('bad'), 1, True, '%')}</td><td class=n>{times(r)}<small>{num(r.get('w_avg'), 0, True, '%')}</small></td>"
                   f"<td class=wrap>{e(top)}<small>{e(note)}</small></td></tr>")
    out.append("</tbody></table></div>")

    out.append("<h3>路線ごとの真ん中の値</h3><div class=scroll><table><thead><tr><th>路線</th><th class=n>銘柄数</th><th class=n>条件を<br>満たした</th><th class=n>セキュリティが<br>下げた日</th>"
               "<th class=n>過去の下落<br>の平均</th><th class=n>PER</th><th class=n>PSR の<br>順位</th><th class=n>高値<br>から</th><th class=wrap>ひとこと</th></tr></thead><tbody>")
    for route in spec["routes"]:
        g = [r for r in stocks if r.get("route") == route]
        if g:
            out.append(f"<tr><td>{e(route)}</td><td class=n>{len(g)}</td><td class=n>{sum(r['verdict'] == 'pass' for r in g)}</td><td class=n>{num(median(r.get('bad') for r in g), 1, True, '%')}</td>"
                       f"<td class=n>{num(median(r.get('w_avg') for r in g), 0, True, '%')}</td><td class=n>{num(median(r.get('per') for r in g), 0)}</td><td class=n>{num(median(r.get('rank') for r in g), 0)}</td>"
                       f"<td class=n>{num(median(r.get('off_high') for r in g), 0, True, '%')}</td><td class=wrap>{e(ROUTE_NOTE.get(key, {}).get(route, ''))}</td></tr>")
    out.append("</tbody></table></div>")

    if key == "defense":
        out.append(GAP.format(chart=scatter(stocks, RULE), table=between(stocks)))
    out.append(f"<h3>条件を全部満たした {len(passed)}銘柄</h3>" + (stock_table(passed) if passed else "<p>ありません。</p>"))
    if near:
        out.append(f"<h3>あと1つで外れた {len(near)}銘柄</h3>" + stock_table(near, why=True))
    if rest:
        out.append(f"<details><summary>そのほかの {len(rest)}銘柄と、外れた理由</summary>" + stock_table(rest, why=True) + "</details>")
    out.append("</section>")
    return "".join(out)


def main():
    data = json.load(open(os.path.join(HERE, "cache", "slot_candidates.json")))
    src = json.load(open(os.path.join(HERE, "research", "slot_etfs.json")))
    rows, rule = data["rows"], data["rule"]
    RULE.update(rule)
    picks = "".join(
        f"<div><h3>{e(src['sectors'][k]['label'])}</h3><div class=now>いまは {e(src['sectors'][k]['slot'])} だけ</div><div class=names>{e(' → '.join(p['names']))}</div><p>{p['why']}</p></div>"
        for k, p in PICKS.items())
    page = f"""<title>3つの枠の候補</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&family=Zen+Kaku+Gothic+New:wght@700&display=swap">
<style>{CSS}</style>
<main>
  <header>
    <div class="date">2026年12月5日 時点</div>
    <h1>3つの枠の候補：防衛・レストラン・飲料</h1>
    <p class="lead">セキュリティ以外の枠のうち、防衛（NOC）・レストラン（MCD）・飲料（PEP）は1銘柄ずつです。その分野のファンドの中身をたどって候補を洗い出し、同じ物差しで測りました。</p>
  </header>

  <section class="box">
    <h2>わかったこと</h2>
    <ul>{''.join(f'<li>{x}</li>' for x in FOUND)}</ul>
  </section>

  <section>
    <h2>枠ごとの案</h2>
    <p class="sub">1つの枠は1日に約5ドルなので、量子や耐量子の部品の枠と同じく、1日に1銘柄ずつ順番に買う形です。まだ案の段階で、積み立ての決まりは変えていません。</p>
    <div class="pick">{picks}</div>
    <p class="note">レストランと飲料・食品を1つの「食の枠」にまとめ、通過した6銘柄（MCD・PEP・HSY・KDP・KR・CASY）を順番に買う形も考えられます。
    残りの10営業日（12/7〜12/18）で4銘柄を順番に買うと、1銘柄あたり2〜3回、合わせて約12ドルずつになります。</p>
  </section>

  <section>
    <h2>測り方</h2>
    <ul>
      <li><b>候補の出し方：</b>各分野のファンドが持っている銘柄と、業種の一覧にある大きな会社を全部並べました。ファンドの中身は12月3〜4日の公表分です。</li>
      <li><b>セキュリティが下げた日：</b>積み立ての22銘柄の平均が1日で2%以上下げた日（2022年2月から163日）の、その銘柄の平均の値動きです。</li>
      <li><b>クラウドが下げた日：</b>AMZN・MSFT・GOOGL の平均が1日で2.5%以上下げた日（80日）の平均です。</li>
      <li><b>過去の下落：</b>2015年からの7回の下落局面（2015〜16年、2018年秋、2020年のコロナ、2021〜22年、2025年の関税、2025年7月〜26年4月のセキュリティ株安、2026年秋の AI 株安）で、上げた回数と平均です。配当込み。</li>
      <li><b>条件：</b>日本の Webull で端株で買える、時価総額が{rule['cap'] * 10:.0f}億ドル以上、下落を{rule['seen']}回以上経験、セキュリティが下げた日の平均が {num(rule['bad'], 1)}% より良い、経験した下落の半分以上で上げた、PSR の順位が{rule['rank']:.0f}未満、売上が伸びていて営業黒字。</li>
    </ul>
    <p class="note">PSR の順位は、PSR をその銘柄自身の2年の中で順位にしたものです（100 がいちばん割高）。PER は直近4四半期の純利益で計算しました。株価は Yahoo、決算と売買の可否は Webull です。</p>
  </section>

  {''.join(chapter(k, src['sectors'][k], rows) for k in ORDER)}

  <section>
    <h2>確かめきれていない点</h2>
    <ul>{''.join(f'<li>{x}</li>' for x in OPEN)}</ul>
  </section>

  <section>
    <h2>出典</h2>
    <ul class="src">
      <li><a href="https://www.ishares.com/us/products/239502/ishares-us-aerospace-defense-etf">iShares U.S. Aerospace &amp; Defense ETF (ITA)</a>（iShares、中身は2026/12/3）</li>
      <li><a href="https://stockanalysis.com/etf/xar/holdings/">ファンドの中身（XAR・PPA・SHLD・MISL・NATO・FITE・PEJ・XLY・RSPD・EATZ・XLP・PBJ・FTXG・RSPS・IYK・KXI）</a>（Stock Analysis、2026/12/3〜4。EATZ は 4/29）</li>
      <li><a href="https://stockanalysis.com/stocks/industry/restaurants/">Restaurants の業種一覧</a>、<a href="https://stockanalysis.com/stocks/industry/beverages-non-alcoholic/">Beverages の業種一覧</a>（Stock Analysis）</li>
      <li>株価：Yahoo Finance。決算、売買の可否：Webull の API。計算：<code>draft/slot_candidates.py</code></li>
      <li>予算：<a href="https://defensescoop.com/2026/04/21/dod-plans-largest-ever-investment-drones-anti-drone-weapons/">DOD plans largest-ever investment in drones, anti-drone weapons</a>（DefenseScoop、2026/4/21）、
        <a href="https://dronexl.co/2026/04/21/pentagon-fy27-75-billion-drone-budget-dawg-largest-boost/">Pentagon FY27 $75 billion drone budget</a>（DroneXL）、
        <a href="https://www.meritalk.com/?p=206750">2027年度のサイバー予算 205億ドル</a>（MeriTalk）、
        <a href="https://www.arrow.com/globalecs/immixgroup/government-sales-insider/cyber-ai-and-autonomous-systems-top-white-house-FY2027-defense-budget/">Cyber, AI and autonomous systems top White House FY2027 defense budget</a>（immixGroup）</li>
      <li>LDOS：<a href="https://finance.yahoo.com/news/leidos-misses-quarterly-revenue-estimates-123117754.html">Leidos misses quarterly revenue estimates on government shutdown impact</a>（Yahoo Finance、2026/2）、
        <a href="https://news.bgov.com/federal-contracting/from-prisons-to-it-dhs-funding-fight-hits-contractors-shares">From Prisons to IT, DHS Funding Fight Hits Contractors' Shares</a>（Bloomberg Government、2026/2/12）、
        <a href="https://www.govconwire.com/articles/leidos-q3-2026-earnings-guidance-raise">Leidos Books $5.5B in Q3 Awards, Raises Full-Year Outlook</a>（GovCon Wire）、
        <a href="https://www.barchart.com/story/news/2495497/is-leidos-holdings-stock-underperforming-the-nasdaq">Is Leidos Holdings Stock Underperforming the Nasdaq?</a>（Barchart）</li>
      <li>LHX：<a href="https://breakingdefense.com/2026/07/l3harris-postpones-missile-unit-ipo-until-mid-2027/">L3Harris postpones missile unit IPO until mid-2027</a>（Breaking Defense、2026/7）、
        <a href="https://www.l3harris.com/newsroom/press-release/2026/06/l3harris-delivering-counter-drone-systems-us-army">L3Harris delivering counter-drone systems to U.S. Army</a>（L3Harris、2026/6）、
        <a href="https://www.webull.com/news/15833194981651456">L3Harris Q3 2026 Earnings Call Transcript</a>（Webull）</li>
      <li>ほかの防衛銘柄：<a href="https://seekingalpha.com/news/4596410-booz-allen-forecasts-11_2b-11_7b-fy2027-revenue-with-6_00-6_35-adjusted-eps-amid-civil">Booz Allen forecasts FY2027 revenue amid civil decline</a>（Seeking Alpha）、
        <a href="https://www.businesswire.com/news/home/20251009077899/en/Leonardo-DRS-Wins-First-Place-in-DoD-Counter-UAS-Competition-Reinforcing-Leadership-in-Air-Defense-Capabilities-for-the-U.S.-Military">Leonardo DRS Wins First Place in DoD Counter UAS Competition</a>（Business Wire）、
        <a href="https://www.bairdmaritime.com/shipbuilding/cash-flow-concerns-drag-huntington-ingalls-shares-despite-earnings-beat">Cash flow concerns drag Huntington Ingalls shares despite earnings beat</a>（Baird Maritime、2026/2）、
        <a href="https://www.fool.com/investing/2026/10/20/why-northrop-grumman-stock-rallied-today/">Why Northrop Grumman Stock Rallied Today</a>（Motley Fool、2026/10/20）</li>
      <li>ドローン株と戦争の織り込み：<a href="https://finance.yahoo.com/markets/stocks/articles/why-aerovironment-stock-crashed-27-135000959.html">Why AeroVironment Stock Crashed 27% in March</a>（Yahoo Finance）、
        <a href="https://wtop.com/news/2026/05/7-best-drone-stocks-to-buy-in-2026-2/">7 Best Drone Stocks to Buy in 2026</a>（WTOP、2026/5）、
        <a href="https://www.defensenews.com/news/your-military/2026/04/02/us-defense-stocks-see-no-iran-war-lift-after-early-surge/">US defense stocks see no Iran war lift after early surge</a>（Defense News、2026/4/2）、
        <a href="https://global.morningstar.com/en-eu/stocks/european-defense-overreaction-potential-peace-deal-ignores-real-drivers-demand">European Defense: Overreaction to Potential Peace Deal</a>（Morningstar）</li>
      <li>KDP：<a href="https://www.keurigdrpepper.com/keurig-dr-pepper-announces-updated-financing-plan-for-jde-peets-acquisition/">Keurig Dr Pepper Announces Updated Financing Plan for JDE Peet's Acquisition</a>（Keurig Dr Pepper、2026/2/23）</li>
    </ul>
  </section>
</main>
{TIP}
"""
    open(OUT, "w").write(page)
    print("wrote", OUT, len(page))


if __name__ == "__main__":
    main()
