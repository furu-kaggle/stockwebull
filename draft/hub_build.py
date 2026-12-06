"""Put the plan's pages into one artifact: a contents page that opens each part inside itself.

  cache/hub/index.html           the contents page and the frame the parts open in (research/hub_index.html)
  cache/hub/<part>.html          the eight parts, each a whole document:
                                 weights, overview, migration, diversification, slots, slotnames   the pages in research/ as they are
                                 assets, candidates                          the two pages written for the dashboard
                                 type (research/asset_hourly.html, pqc_candidates.html), here with a small stand-in
                                 for what that type gave them: its style tokens, d3, and `dash` (data, calc, draw)
  cache/hub/data/*.json          the rows those two pages read, one record a line

The artifact is https://claude.ai/artifact/N7AzeRVz7cSfTksXYU7mks . To bring it up to date: run the scripts that write
the numbers (asset_hourly.py; weights_view.py <the next trading day>; pqc_value.py at the weekend), run this, and
publish cache/hub/index.html to that address with the other files of cache/hub beside it (root draft/cache/hub; the
list of files is printed at the end). The contents page says which morning the weights part looks ahead to; that
line is filled in here from cache/weights_view.json.

Usage: python draft/hub_build.py
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
RESEARCH, CACHE = os.path.join(HERE, "research"), os.path.join(HERE, "cache")
OUT = os.path.join(CACHE, "hub")
PLAIN = {"weights": "weight_strategy.html", "overview": "strategy_overview.html", "migration": "pqc_migration.html",
         "diversification": "diversification_report.html", "slots": "slots_outlook.html", "slotnames": "slot_candidates.html"}
DASH = {"assets": ("asset_hourly.html", {"assets": "asset_hourly.json", "positions": "asset_by_symbol.json", "bench": "asset_vs_index.json",
                                           "extended": "asset_extended.json", "after": "asset_after_hours.json"}),
        "candidates": ("pqc_candidates.html", {"candidates": "pqc_candidates.json"})}

# A part is opened as file.html#dark or #light when the viewer has chosen a theme; the contents page changes it later.
THEME = """<script>(function(){var t=location.hash.slice(1);if(t==="dark"||t==="light")document.documentElement.dataset.theme=t;})();</script>"""
HEAD = """<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<style>:root{color-scheme:light}body{margin:0;font:14px -apple-system,BlinkMacSystemFont,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style>""" + THEME

LIGHT = """--color-fg:#1c1b19; --color-fg-muted:#6b6862; --color-bg:#ffffff; --color-panel:#f7f6f3; --color-border-line:#e3e1db; --color-ok:#1a7f4b; --color-warn:#b26a00; --color-bad:#c0392b;
  --cds-chart-muted:#9a978f; --cds-chart-grid:#ecebe6; --cds-chart-axis:#c9c6be; --cds-chart-reference:#8a877f; --cds-text-secondary:#6b6862; --cds-surface-popover:#fff; --cds-border:#d9d6cf; --cds-shadow-popover:0 4px 16px rgba(0,0,0,.12);"""
DARK = """--color-fg:#eceae4; --color-fg-muted:#a09d95; --color-bg:#1b1a18; --color-panel:#242320; --color-border-line:#3a3833; --color-ok:#4cc38a; --color-warn:#e0a040; --color-bad:#f0776a;
  --cds-chart-muted:#77746c; --cds-chart-grid:#2c2b27; --cds-chart-axis:#4a4842; --cds-chart-reference:#8a877f; --cds-text-secondary:#a09d95; --cds-surface-popover:#2a2926; --cds-border:#45433d; --cds-shadow-popover:0 4px 16px rgba(0,0,0,.5); color-scheme: dark;"""
DASH_HEAD = HEAD + """
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&display=swap">
<style>
:root { @@light@@
  --font-anthropic-sans: "Noto Sans JP", system-ui, -apple-system, "Hiragino Sans", sans-serif; --font-anthropic-serif: "Noto Sans JP", system-ui, -apple-system, "Hiragino Sans", sans-serif;
  --cds-font-size-caption:12px; --cds-font-size-body:15px; --cds-font-size-heading:17px; --cds-font-size-title:26px; --cds-font-weight-medium:500;
  --cds-gap-xs:4px; --cds-gap-sm:8px; --cds-gap-md:12px; --cds-gap-lg:16px; --cds-gap-xl:28px; --cds-pad-xs:4px; --cds-pad-sm:8px; --cds-pad-md:12px; --cds-pad-lg:16px; --cds-pad-xl:24px; --cds-radius:8px; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { @@dark@@ } }
:root[data-theme="dark"] { @@dark@@ }
body { background: var(--color-bg); color: var(--color-fg); font-size: 14px; line-height: 1.6; padding-block: 20px 48px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
#dash-root { max-width: 1080px; margin: 0 auto; }
.dash-skeleton { color: transparent !important; background: var(--color-panel); border-radius: 4px; }
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>
</head><body><div id="dash-root">@@body@@</div>
<script>
(function () {
  const SOURCES = @@sources@@;
  const LIGHT = ['#2a78d6', '#d97a2b', '#2e9e6b', '#9a55c9', '#cf4d6b', '#2a9fb0', '#a38c22', '#6f7480'], DARK = ['#3987e5', '#e08a3c', '#35a877', '#b06fd6', '#d95f7a', '#3bb3c4', '#b8a13a', '#8a8f98'];
  const rows = {}, state = {}, calcs = {}, draws = [];
  let made = {};
  const dark = () => { const t = document.documentElement.dataset.theme; return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; };
  const data = (id) => {
    if (id in SOURCES) return { status: state[id] || 'loading', data: rows[id] || [] };
    const c = calcs[id];
    if (!c) return { status: 'error', data: [] };
    const inputs = c.inputs.map(data), waiting = inputs.find((i) => i.status !== 'ok');
    if (waiting) return { status: waiting.status, data: [] };
    if (!(id in made)) made[id] = c.fn(...inputs.map((i) => i.data));
    return { status: 'ok', data: made[id] };
  };
  window.dash = { get colors() { return dark() ? DARK : LIGHT; }, calc: (id, o) => { calcs[id] = o; }, data, draw: (name, fn) => { draws.push([name, fn]); }, onData: () => {} };
  const run = () => draws.forEach(([name, fn]) => document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => { try { fn(el); } catch (e) { console.error(name, e); } }));
  window.addEventListener('DOMContentLoaded', () => {
    run();
    for (const id in SOURCES)
      fetch(SOURCES[id]).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then((v) => { rows[id] = v; state[id] = 'ok'; }, () => { state[id] = 'error'; })
        .then(() => { made = {}; run(); });
  });
  let timer;
  window.addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(run, 60); });
})();
</script>
@@script@@
</body></html>"""


def main():
    os.makedirs(os.path.join(OUT, "data"), exist_ok=True)
    files = []
    index = open(os.path.join(RESEARCH, "hub_index.html")).read()
    view = os.path.join(CACHE, "weights_view.json")
    if os.path.exists(view):
        _, month, day = json.load(open(view))["next_day"].split("-")
        index = re.sub(r"<!--weights-->.*?<!--/weights-->", f"{int(month)}/{int(day)} の朝の見込み", index)
    open(os.path.join(OUT, "index.html"), "w").write(index)
    for part, name in PLAIN.items():
        page = open(os.path.join(RESEARCH, name)).read()
        open(os.path.join(OUT, part + ".html"), "w").write(HEAD + "</head><body>\n" + page + "\n</body></html>")
        files.append(part + ".html")
    for part, (name, sources) in DASH.items():
        page = open(os.path.join(RESEARCH, name)).read()
        a, b = page.index("<script>"), page.index("</script>") + len("</script>")
        for source, cached in sources.items():
            rows = json.load(open(os.path.join(CACHE, cached)))["rows"]
            with open(os.path.join(OUT, "data", source + ".json"), "w") as f:
                f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
            files.append(f"data/{source}.json")
        html = DASH_HEAD
        for mark, text in dict(light=LIGHT, dark=DARK, body=page[:a] + page[b:], script=page[a:b],
                               sources=json.dumps({s: f"data/{s}.json" for s in sources})).items():
            html = html.replace("@@" + mark + "@@", text)
        open(os.path.join(OUT, part + ".html"), "w").write(html)
        files.append(part + ".html")
    print("built", OUT)
    print("files:", json.dumps(sorted(files)))
    print("sizes:", {f: os.path.getsize(os.path.join(OUT, f)) for f in ["index.html"] + sorted(files)})


if __name__ == "__main__":
    main()
