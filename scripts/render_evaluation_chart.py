"""Render the README real-PR evaluation chart (light and dark SVG) from the result JSON.

Usage: python scripts/render_evaluation_chart.py .

Reads docs/evaluation/real-prs-{baseline,reexport,methods}.json and writes
docs/assets/real-pr-evaluation-{light,dark}.svg. Colors are a validated
two-series categorical pair; every bar carries a visible value label.
"""

import json, sys
root = sys.argv[1]
steps = [("Baseline", "baseline"), ("+ package exports", "reexport"), ("+ class hierarchy", "methods")]
data = []
for label, name in steps:
    d = json.load(open(f"{root}/docs/evaluation/real-prs-{name}.json"))
    rs = [r for r in d["results"] if r["edited_tests"]]
    hits = sum(len(r["hits"]) for r in rs); rel = sum(len(r["edited_tests"]) for r in rs); pred = sum(len(r["predicted_tests"]) for r in rs)
    data.append((label, hits / rel, hits / pred, sum(1 for r in rs if r["hits"]), len(rs)))

THEMES = {
    "light": dict(surface="#ffffff", text="#191919", muted="#666666", grid="#e6e6e6", axis="#bdbdbd", s1="#257de0", s2="#f47230"),
    "dark": dict(surface="#0d1117", text="#efefef", muted="#9c9c9c", grid="#2a2f36", axis="#4a4f57", s1="#338ced", s2="#e76624"),
}
W, H = 760, 330
left, right, top, bottom = 56, 24, 78, 58
pw, ph = W - left - right, H - top - bottom
ymax = 1.0
def y(v): return top + ph - v / ymax * ph

def bar(x, w, v, color, surface):
    # flat at baseline, 4px rounded top
    yt = y(v); yb = y(0); r = 4
    return (f'<path d="M{x:.1f},{yb:.1f} V{yt + r:.1f} Q{x:.1f},{yt:.1f} {x + r:.1f},{yt:.1f} '
            f'H{x + w - r:.1f} Q{x + w:.1f},{yt:.1f} {x + w:.1f},{yt + r:.1f} V{yb:.1f} Z" fill="{color}"/>')

for mode, t in THEMES.items():
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
           f'aria-label="ChangeGuard on 30 real pull requests: recall rose from 0.30 to 0.53 across three steps; edit precision went 0.50, 0.38, 0.41.">',
           f'<rect width="{W}" height="{H}" rx="8" fill="{t["surface"]}"/>',
           f'<g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">',
           f'<text x="{left - 32}" y="30" font-size="16" font-weight="600" fill="{t["text"]}">ChangeGuard on 30 real pull requests</text>',
           f'<text x="{left - 32}" y="50" font-size="12.5" fill="{t["muted"]}">Test files the PR author edited, predicted before the author touched any test (held-out method)</text>']
    # legend (top right)
    lx = W - right - 196
    for i, (name, key) in enumerate((("Recall", "s1"), ("Edit precision", "s2"))):
        xx = lx + i * 86
        out.append(f'<rect x="{xx}" y="22" width="10" height="10" rx="2" fill="{t[key]}"/>')
        out.append(f'<text x="{xx + 15}" y="31" font-size="12" fill="{t["text"]}">{name}</text>')
    # grid + y axis labels
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{t["axis"] if v == 0 else t["grid"]}" stroke-width="1"/>')
        out.append(f'<text x="{left - 8}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end" fill="{t["muted"]}">{v:.2f}</text>')
    group = pw / len(data); bw = 46; gap = 2
    for i, (label, recall, precision, hit, n) in enumerate(data):
        cx = left + group * i + group / 2
        x1 = cx - bw - gap / 2; x2 = cx + gap / 2
        for x, v, key in ((x1, recall, "s1"), (x2, precision, "s2")):
            out.append(bar(x, bw, v, t[key], t["surface"]))
            out.append(f'<text x="{x + bw / 2:.1f}" y="{y(v) - 7:.1f}" font-size="12" font-weight="600" text-anchor="middle" fill="{t["text"]}">{v:.2f}</text>')
        out.append(f'<text x="{cx:.1f}" y="{y(0) + 20:.1f}" font-size="12.5" text-anchor="middle" fill="{t["text"]}">{label}</text>')
        out.append(f'<text x="{cx:.1f}" y="{y(0) + 37:.1f}" font-size="11.5" text-anchor="middle" fill="{t["muted"]}">{hit}/{n} PRs with a correct test</text>')
    out += ["</g>", "</svg>"]
    open(f"{root}/docs/assets/real-pr-evaluation-{mode}.svg", "w").write("\n".join(out) + "\n")
print(data)
