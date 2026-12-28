"""One picture for each paper trade: the 1-minute candles with entry, stop, target and exit, and below them who was in a hurry."""
from __future__ import annotations

from html import escape

from .archive import Orders
from .cases import Case
from .chart import Chart
from .names import ist

INK, SOFT, GRID, PAPER, UP, DOWN = "#191919", "#666666", "#e7e7e7", "#ffffff", "#257de0", "#ec4647"
W, H, L, R, TOP, LOW = 960, 446, 12, 178, 50, 92


def picture(c: Case, ch: Chart, od: Orders, now: float) -> str:
    t = c.trade or {}
    end = t.get("exit_ts") or c.end or now
    a, b = c.ts - max(3600, 0.5 * (end - c.ts)), min(now, end + max(3600, 0.5 * (end - c.ts)))
    step = max(1, int((b - a) / 60 // 170) + 1)                       # so many minutes in one candle
    k = ch.between(a, b)
    ts, o, h, l, cl = (x[k] for x in (ch.t, ch.o, ch.h, ch.l, ch.c))  # noqa: E741
    if len(ts) < 5:
        return ""
    g = [slice(i, i + step) for i in range(0, len(ts), step)]
    s, p = c.side, c.price
    lines = [("target", p + s * c.target), ("entry", p), ("stop", p - s * c.stop)]
    lo, hi = min(l.min(), p - c.stop if s > 0 else p), max(h.max(), p + c.stop if s < 0 else p)
    show = [x for x in lines if lo - 0.4 * (hi - lo) <= x[1] <= hi + 0.4 * (hi - lo)]
    lo, hi = min(lo, *(x[1] for x in show)), max(hi, *(x[1] for x in show))
    pad = 0.04 * (hi - lo)
    lo, hi = lo - pad, hi + pad
    bottom = H - LOW - 26
    x = lambda q: L + (q - a) / (b - a) * (W - L - R)  # noqa: E731
    y = lambda q: TOP + (hi - q) / (hi - lo) * (bottom - TOP)  # noqa: E731
    d = 2
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="system-ui,-apple-system,Segoe UI,sans-serif" font-size="12"><rect width="{W}" height="{H}" fill="{PAPER}"/>',
           f'<text x="{L}" y="18" fill="{SOFT}">{step}-minute candles, India time. Hollow blue: up. Filled red: down.</text>']
    first = int(a // 1800 + 1) * 1800
    every = max(1, round((b - a) / 1800 / 8)) * 1800
    for q in range(first, int(b), every):
        if x(q) < W - R - 20:
            out.append(f'<line x1="{x(q):.1f}" x2="{x(q):.1f}" y1="{TOP}" y2="{H - 20}" stroke="{GRID}"/><text x="{x(q):.1f}" y="{H - 6}" fill="{SOFT}" text-anchor="middle">{ist(q, "%H:%M")}</text>')
    out.append(f'<rect x="{x(max(a, c.ts)):.1f}" y="{TOP}" width="{max(1, x(min(b, end)) - x(c.ts)):.1f}" height="{bottom - TOP}" fill="#f3f3f3"/>')
    w = max(1.5, (W - L - R) / len(g) * 0.62)
    for q in g:
        up = cl[q][-1] >= o[q][0]
        m, col = x(ts[q][0] + 30 * step), UP if up else DOWN
        y1, y2 = y(max(o[q][0], cl[q][-1])), y(min(o[q][0], cl[q][-1]))
        out.append(f'<line x1="{m:.1f}" x2="{m:.1f}" y1="{y(h[q].max()):.1f}" y2="{y(l[q].min()):.1f}" stroke="{col}"/><rect x="{m - w / 2:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{max(1, y2 - y1):.1f}" fill="{PAPER if up else col}" stroke="{col}"/>')
    used: list[float] = []
    for name, v in sorted(show, key=lambda z: -z[1]):
        at = y(v) + 4
        while any(abs(at - u) < 14 for u in used):
            at += 14
        used.append(at)
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{INK if name == "entry" else SOFT}" stroke-width="1.5"{"" if name == "entry" else " stroke-dasharray=\"6 4\""}/>'
                   f'<text x="{W - R + 8}" y="{at:.1f}" fill="{INK}">{name} {v:,.{d}f}</text>')
    gone = [n for n, v in lines if (n, v) not in show]
    if gone:
        v = dict(lines)[gone[0]]
        out.append(f'<text x="{W - R + 8}" y="{TOP - 10}" fill="{SOFT}">{gone[0]} {v:,.{d}f}, outside</text>')
    begin, over = t.get("entry_ts") or c.ts, end if c.result != "open" else 0
    close = over and x(over) - x(begin) < 110
    for when, name, v, side in ((begin, "bought" if s > 0 else "sold", t.get("entry_spot") or p, "end" if close else "middle"), (over, "out", t.get("exit_spot") or p, "start" if close else "middle")):
        if when and a <= when <= b:
            out.append(f'<circle cx="{x(when):.1f}" cy="{y(min(max(v, lo), hi)):.1f}" r="5" fill="{INK}" stroke="{PAPER}" stroke-width="2"/><text x="{x(when):.1f}" y="{TOP - 10}" fill="{INK}" font-weight="600" text-anchor="{side}">{name} {ist(when, "%H:%M")}</text>')
    zero, tall = H - LOW / 2 - 14, LOW / 2 - 12
    out.append(f'<line x1="{L}" x2="{W - R}" y1="{zero:.1f}" y2="{zero:.1f}" stroke="{SOFT}"/><text x="{W - R + 8}" y="{zero - 14:.1f}" fill="{INK}">more bought</text><text x="{W - R + 8}" y="{zero + 20:.1f}" fill="{INK}">more sold</text>'
               f'<text x="{W - R + 8}" y="{zero + 3:.1f}" fill="{SOFT}">estimate, 5 minutes</text>')
    for q in range(int(a // 300 + 1) * 300, int(b) + 1, 300):
        v = od.share(q, 5)
        if v is not None and x(q) <= W - R + 1:
            v = max(-1.0, min(1.0, v / 0.5))
            wide = max(2, (W - L - R) * 300 / (b - a) - 2)
            out.append(f'<rect x="{x(q) - wide:.1f}" y="{zero - max(0, v) * tall:.1f}" width="{wide:.1f}" height="{abs(v) * tall:.1f}" fill="{UP if v > 0 else DOWN}"/>')
    title = f"{c.market} {'buy' if s > 0 else 'sell'} {ist(c.ts)}"
    return out[0] + f"<title>{escape(title)}</title>" + "".join(out[1:]) + "</svg>"
