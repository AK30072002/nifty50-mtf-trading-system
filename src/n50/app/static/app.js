"use strict";
const $ = id => document.getElementById(id);
const TFS = ["1m", "3m", "5m", "10m", "15m", "30m", "1h", "4h", "1D", "1W"];
let sym = "NIFTY", tf = "5m", busy = false, sig = [];

// All text goes in as text, never as HTML, because news headlines come from outside.
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) k === "class" ? e.className = v : k.startsWith("on") ? e.addEventListener(k.slice(2), v) : k === "style" ? e.style.cssText = v : e.setAttribute(k, v);
  for (const k of kids.flat(3)) if (k !== null && k !== undefined && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
}
function s(tag, attrs, ...kids) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : e.setAttribute(k, v);
  e.append(...kids);
  return e;
}
const put = (id, ...k) => $(id).replaceChildren(...k.flat(3).filter(Boolean));
const cr = x => { const a = Math.abs(x), t = a >= 1e7 ? (a / 1e7).toFixed(a >= 1e8 ? 0 : 1) + " cr" : (a / 1e5).toFixed(a >= 1e6 ? 0 : 1) + " lakh"; return (x < 0 ? "−₹" : "+₹") + t; };
const nf = d => new Intl.NumberFormat("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
const N0 = nf(0), N1 = nf(1), N2 = nf(2);
const num = (x, f = N2) => x === null || x === undefined ? "–" : f.format(x);
const rs = x => (x < 0 ? "−₹" : "₹") + N0.format(Math.abs(x));
const pct = (x, d = 0) => x === null || x === undefined ? "–" : (100 * x).toFixed(d) + "%";
const sgn = (x, d = 2) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(d);
const cls = x => x > 0 ? "up" : x < 0 ? "down" : "dim";
const T = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false });
const D = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" });
const at = t => T.format(new Date(t * 1000)), day = t => D.format(new Date(t * 1000));
const NAMES = { swing: "15m setup, 5m entry", step_scalp: "5m setup, 1m entry", pullback: "Pullback trade", day_trend: "Day trend", momentum: "Momentum", order_flow: "Order flow", stock_block: "Stock block", mtf: "Multi-timeframe", failed_breakout: "Failed breakout", value_area_break: "Value-area break", opening_range: "Opening range", scalp: "Scalp", closing_auction: "Closing auction" };
const nm = k => k.endsWith("_waited") ? `${nm(k.slice(0, -7))}, while waiting` : NAMES[k] || k;
const sidePill = x => x ? h("span", { class: "pill " + (x === "LONG" ? "up" : "down") }, x === "LONG" ? "▲ Long" : "▼ Short") : null;
const trend = t => t === "up" ? h("span", { class: "up" }, "▲ Up") : t === "down" ? h("span", { class: "down" }, "▼ Down") : h("span", { class: "dim" }, "Sideways");
const table = (heads, rows) => [h("thead", {}, h("tr", {}, heads.map(([t, n]) => h("th", { class: n ? "n" : "" }, t)))), h("tbody", {}, rows)];
const post = p => fetch(p, { method: "POST", headers: { "x-n50": "1" } });
const none = t => h("p", { class: "empty" }, t);

function tip(ev, text) { const t = $("tip"); t.textContent = text; t.hidden = false; const w = t.offsetWidth; t.style.left = Math.min(ev.clientX + 14, innerWidth - w - 8) + "px"; t.style.top = ev.clientY + 14 + "px"; }
const untip = () => { $("tip").hidden = true; };

function drawChart(c, row) {
  const W = $("plot").clientWidth || 900, all = c.running ? [...c.closed, c.running] : c.closed, rows = all.slice(W < 600 ? -45 : -90);
  if (rows.length < 2) return put("plot", none("Not enough candles yet."));
  const H = Math.max(400, $("plot").clientHeight), R = 104, B = 24, n = rows.length, cw = (W - R) / n;
  const lines = [];
  if (row && row.side && row.status === "confirmed") lines.push([row.entry[0], "Entry", "var(--ink)", ""], [row.stop, "Stop", "var(--down)", ""], [row.target, "Target", "var(--up)", ""]);
  const L = { prev_high: "Prev. day high", prev_low: "Prev. day low", or_high: "Opening high", or_low: "Opening low", vwap: "VWAP", va_high: "Value area high", va_low: "Value area low" };
  let lo = Math.min(...rows.map(r => r[3])), hi = Math.max(...rows.map(r => r[2]));
  const span = hi - lo;
  for (const l of lines) if (l[0] > lo - span * .6 && l[0] < hi + span * .6) { lo = Math.min(lo, l[0]); hi = Math.max(hi, l[0]); }
  if (tf !== "1D" && tf !== "1W") for (const [k, v] of Object.entries(c.levels)) if (v > lo && v < hi) lines.push([v, L[k], "var(--dim)", "2 4"]);
  const pad = (hi - lo) * .04 || 1; lo -= pad; hi += pad;
  const V = 74, y = v => 8 + (hi - v) / (hi - lo) * (H - B - V - 8), x = i => i * cw + cw / 2;
  const g = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${c.symbol} ${c.tf} candles` });
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000].find(k => (hi - lo) / k <= 7) || 5000;
  const used = [];
  for (let v = Math.ceil(lo / step) * step; v < hi; v += step) g.append(s("line", { x1: 0, x2: W - R, y1: y(v), y2: y(v), stroke: "var(--grid)" }));
  for (const [made, a, b, side] of c.blocks || []) {
    if (b < lo || a > hi) continue;
    const i = rows.findIndex(r => r[0] >= made - 60), x0 = i < 0 ? 0 : x(i) - cw / 2, y0 = y(Math.min(b, hi)), y1 = y(Math.max(a, lo));
    g.append(s("rect", { x: x0, width: W - R - x0, y: y0, height: Math.max(3, y1 - y0), fill: `var(${side === "LONG" ? "--up" : "--down"})`, "fill-opacity": .16 }));
  }
  const every = Math.ceil(n / Math.min(9, (W - R) / 60));
  rows.forEach((r, i) => { if (i % every === 0) g.append(s("text", { x: x(i), y: H - 6, "text-anchor": "middle" }, tf === "1D" || tf === "1W" || tf === "4h" || tf === "1h" ? day(r[0]) : at(r[0]))); });
  rows.forEach((r, i) => {
    const [, o, a, b, cl] = r, run = c.running && i === n - 1, col = cl >= o ? "var(--up)" : "var(--down)", bw = Math.max(1.5, cw - 2);
    g.append(s("line", { x1: x(i), x2: x(i), y1: y(a), y2: y(b), stroke: col, "stroke-width": 1 }));
    g.append(s("rect", { x: x(i) - bw / 2, width: bw, y: y(Math.max(o, cl)), height: Math.max(1, Math.abs(y(o) - y(cl))), fill: run ? "var(--panel)" : col, stroke: run ? col : "none", "stroke-dasharray": run ? "3 2" : "none" }));
  });
  for (const [v, t, col, dash] of lines) {
    if (v < lo || v > hi) continue;
    g.append(s("line", { x1: 0, x2: W - R, y1: y(v), y2: y(v), stroke: col, "stroke-width": dash ? 1 : 1.5, "stroke-dasharray": dash || "none" }));
    if (!used.some(u => Math.abs(u - y(v)) < 13)) { used.push(y(v)); g.append(s("text", { x: W - R + 6, y: y(v) + 4 }, `${t}`)); }
  }
  for (let v = Math.ceil(lo / step) * step; v < hi; v += step) if (!used.some(u => Math.abs(u - y(v)) < 13)) g.append(s("text", { x: W - R + 6, y: y(v) + 4 }, N0.format(v)));
  const top = Math.max(1, ...rows.map(r => (r[5] || 0) + (r[6] || 0))), base = H - B, vh = v => v / top * (V - 14);
  rows.forEach((r, i) => {
    const bw = Math.max(1.5, cw - 2), b = vh(r[5] || 0), q = vh(r[6] || 0);
    if (q) g.append(s("rect", { x: x(i) - bw / 2, width: bw, y: base - q, height: q, fill: "var(--down)" }));
    if (b) g.append(s("rect", { x: x(i) - bw / 2, width: bw, y: base - q - b - (q ? 1 : 0), height: b, fill: "var(--up)" }));
  });
  g.append(s("text", { x: W - R + 6, y: base - V / 2 + 8 }, "Volume"));
  const cross = s("line", { y1: 0, y2: H - B, stroke: "var(--dim)", "stroke-width": 1, visibility: "hidden" });
  g.append(cross, s("rect", {
    x: 0, y: 0, width: W - R, height: H - B, fill: "transparent",
    onmousemove: ev => {
      const b = g.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - b.left) * W / b.width / cw))), r = rows[i];
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      tip(ev, `${day(r[0])} ${at(r[0])}${c.running && i === n - 1 ? "  (running)" : ""}\nOpen  ${N2.format(r[1])}\nHigh  ${N2.format(r[2])}\nLow   ${N2.format(r[3])}\nClose ${N2.format(r[4])}${(r[5] || r[6]) ? `\nBought ${c.symbol === "NIFTY" ? N0.format(r[5]) : cr(r[5]).slice(1)}\nSold   ${c.symbol === "NIFTY" ? N0.format(r[6]) : cr(r[6]).slice(1)}` : ""}`);
    }, onmouseleave: () => { untip(); cross.setAttribute("visibility", "hidden"); }
  }));
  if (!$("tip").hidden && $("plot").matches(":hover")) return; // do not redraw under the pointer
  put("plot", g);
  put("legend", h("span", {}, h("i", { style: "border-color:var(--up)" }), "Up candle"), h("span", {}, h("i", { style: "border-color:var(--down)" }), "Down candle"), c.running && h("span", {}, "Dashed outline: running candle, not closed yet"), h("span", {}, `Volume bars: bought (blue) and sold (red)${c.symbol === "NIFTY" ? " in NIFTY futures" : ""}, since the program started`), (c.blocks || []).length ? h("span", {}, "Shaded: zone where a burst of large orders traded") : null);
}

function drawTimeframes(rows) {
  sig = rows;
  $("tfsym").textContent = sym;
  put("tf", table([["Timeframe"], ["Trend"], ["Signal"], ["Entry", 1], ["Stop", 1], ["Target", 1], ["Hit rate", 1], ["Running candle"], ["Why"]], rows.map(r => {
    const on = r.status === "confirmed", mid = r.entry && (Math.abs(r.entry[0] - r.entry[1]) < .01 ? num(r.entry[0], N1) : `${num(r.entry[0], N1)}–${num(r.entry[1], N1)}`);
    return h("tr", {},
      h("td", {}, h("strong", {}, r.tf)), h("td", {}, r.trend ? trend(r.trend) : "–"),
      h("td", {}, on ? sidePill(r.side) : h("span", { class: "dim" }, r.status === "none" ? "No setup" : r.status[0].toUpperCase() + r.status.slice(1))),
      h("td", { class: "n" }, on ? mid : "–"), h("td", { class: "n" }, on ? num(r.stop, N1) : "–"), h("td", { class: "n" }, on ? num(r.target, N1) : "–"),
      h("td", { class: "n" }, r.rate === null ? h("span", { class: "dim" }, r.n ? `${r.n} so far` : "–") : `${pct(r.rate)} of ${r.n}`),
      h("td", {}, r.running ? [r.running.side ? h("span", {}, "Forming ", sidePill(r.running.side), " ") : null, h("span", { class: "dim" }, tf === "1D" ? "" : `closes ${r.tf === "1W" || r.tf === "1D" ? day(r.running.ends) : at(r.running.ends)}`)] : "–"),
      h("td", { class: "why" }, r.reasons.slice(0, 3).join("; ") || "–"));
  })));
}

const kv = (...p) => h("dl", {}, p.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
function tradeCard(p) {
  return h("div", { class: "card" }, h("h3", {}, h("span", {}, p.contract), h("span", { class: cls(p.net) }, rs(p.net))),
    kv(["Why", nm(p.strategy)], ["Direction", sidePill(p.side)], ["Lots", `${p.lots} (${p.qty} units)`], ["Premium", `${num(p.premium_in)} → ${num(p.premium_now)}`],
      ["Stop / target", `${num(p.stop, N1)} / ${num(p.target, N1)}`], ["Price now", num(p.spot, N1)], ["Planned loss at stop", rs(p.planned_loss)], ["Out by", (p.exit_by - p.entry_ts > 72000 ? day(p.exit_by) + ", " : "") + at(p.exit_by)],
      ...(p.plan.win === undefined ? [] : [["Chance of a profit", pct(p.plan.win)], ["Average result expected", rs(p.plan.average)], ["Worst 1 in 20, on average", rs(-p.plan.worst)], p.plan.trial ? ["Kind", "Trial: edge not proven"] : ["Sensible from capital of", rs(p.plan.capital_needed)]]),
      p.odds && ["By chance alone: target / stop", `${pct(p.odds.target)} / ${pct(p.odds.stop)}`]));
}

function drawFootprint(v) {
  $("quality").textContent = `NIFTY futures, 3 minutes, ${v.quality}`;
  if (!v.footprint.length) return put("footprint", none("Waiting for futures trades."));
  const mx = Math.max(1, ...v.footprint.flatMap(b => b.cells.flatMap(c => [c[1], c[2]])));
  const cell = (q, col) => h("td", { style: `background:color-mix(in srgb, var(${col}) ${Math.round(70 * q / mx)}%, transparent)` }, q ? N0.format(q) : "");
  put("footprint", h("div", { class: "fp" }, v.footprint.slice(-5).map(b => h("div", {}, h("h3", {}, at(b.start), " ", h("span", { class: cls(b.delta) }, "net " + (b.delta > 0 ? "+" : "−") + N0.format(Math.abs(b.delta)))),
    h("table", {}, h("tbody", {}, b.cells.slice(0, 16).map(c => h("tr", {}, cell(c[1], "--down"), h("td", {}, N0.format(c[0])), cell(c[2], "--up")))))))),
    h("p", { class: "note" }, "Left: sold at the bid. Middle: price. Right: bought at the ask. ", v.big_trades.length ? "Largest single trades: " + v.big_trades.slice(0, 3).map(t => `${t.side === "buy" ? "bought" : "sold"} ${N0.format(t.qty)} at ${N1.format(t.price)} (${at(t.at)})`).join(", ") + "." : ""));
}

function drawEquity(e) {
  if (e.length < 2) return put("equity", none("The capital line appears after the first closed trade."));
  const W = $("equity").clientWidth || 700, H = 130, R = 60, lo = Math.min(0, ...e), hi = Math.max(0, ...e), y = v => 8 + (hi - v) / (hi - lo || 1) * (H - 16), x = i => i / (e.length - 1) * (W - R);
  const g = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": "Total profit or loss after each trade" });
  const dot = s("circle", { r: 4, fill: "var(--up)", stroke: "var(--panel)", "stroke-width": 2, cx: x(e.length - 1), cy: y(e.at(-1)) });
  g.append(s("line", { x1: 0, x2: W - R, y1: y(0), y2: y(0), stroke: "var(--line)" }), s("polyline", { points: e.map((v, i) => `${x(i)},${y(v)}`).join(" "), fill: "none", stroke: "var(--up)", "stroke-width": 2, "stroke-linejoin": "round" }), dot,
    s("text", { x: W - R + 8, y: y(e.at(-1)) + 4 }, rs(e.at(-1))));
  if (Math.abs(y(0) - y(e.at(-1))) > 14) g.append(s("text", { x: W - R + 8, y: y(0) + 4 }, "₹0"));
  g.append(s("rect", { width: W - R, height: H, fill: "transparent", onmousemove: ev => { const b = g.getBoundingClientRect(), i = Math.max(0, Math.min(e.length - 1, Math.round((ev.clientX - b.left) / b.width * W / (W - R) * (e.length - 1)))); dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(e[i])); tip(ev, `After trade ${i}: ${rs(e[i])}`); }, onmouseleave: untip }));
  put("equity", g);
}

const pick = x => h("button", { class: "link", title: `Show the ${x} chart`, onclick: () => { sym = x; $("symbol").value = x; loop(); scrollTo({ top: 0 }); } }, x);

function drawOdds(o, q, steps) {
  const up = o.p, s = o.score, lead = Math.max(up, 1 - up), side = up >= .5 ? "up" : "down";
  put("odds", steps ? h("p", { style: "margin:0 0 8px" }, h("strong", {}, "Timeframes: "), steps + ".") : null, q ? h("p", { style: "margin:0 0 8px" }, "NIFTY is ", h("strong", { class: q.side ? (q.side > 0 ? "up" : "down") : "dim" }, q.text), `. Range ${N0.format(q.low)} to ${N0.format(q.high)}; ${pct(q.straight)} of the last hour’s ground was progress.`) : null,
    h("div", { class: "big " + (lead < .53 ? "dim" : side) }, lead < .53 ? "Even" : `${pct(lead)} ${side}`),
    h("div", { class: "oddsbar" }, h("div", { style: `flex:${up};background:var(--up)` }), h("div", { style: `flex:${1 - up};background:var(--down)` })),
    h("div", { class: "ends" }, h("span", {}, `Up ${pct(up)}`), h("span", {}, `Down ${pct(1 - up)}`)),
    h("table", { class: "evid" }, ...table([["Live evidence"], ["Says"], ["Shifts odds by", 1], ["Right so far", 1]], o.table.map(e => h("tr", {}, h("td", {}, e.name), h("td", {}, e.side ? h("span", { class: e.side > 0 ? "up" : "down" }, e.side > 0 ? "▲ Up" : "▼ Down") : h("span", { class: "dim" }, "–")),
      h("td", { class: "n", title: `Started at ×${e.start.toFixed(2)}` }, "×" + e.now.toFixed(2)), h("td", { class: "n dim" }, e.n ? `${e.right} of ${e.n}` : "–"))))),
    h("p", { class: "note" }, s.tests ? `Checked live ${s.tests} times: right ${s.right}. ${s.strong ? `When it said 55% or more, it was right ${s.strong_right} of ${s.strong} (${pct(s.strong_right / s.strong)}), having claimed ${pct(s.strong_said)} on average.` : ""}` : "No live checks finished yet. Each one waits for NIFTY to move one average 5-minute range up or down."));
}

function flowRows(rows) {
  return rows.length ? table([["Stock"], ["Order strength"], ["5 min", 1], ["30 min", 1], ["Activity", 1], ["Change", 1]], rows.map(r => h("tr", {}, h("td", {}, pick(r.symbol)),
    h("td", { style: "width:26%;min-width:64px" }, h("span", { class: "pushbar", title: `Strength ${Math.abs(r.score)} of 100. Net orders in 5 minutes are ${pct(r.push)} of the usual trade.`, style: `width:${.92 * Math.abs(r.score)}%;background:var(${r.score >= 0 ? "--up" : "--down"})` })),
    h("td", { class: "n " + cls(r.net5) }, cr(r.net5)), h("td", { class: "n " + cls(r.net30) }, cr(r.net30)), h("td", { class: "n" }, r.busy === null ? "–" : r.busy.toFixed(1) + "×"), h("td", { class: "n " + cls(r.change) }, sgn(r.change) + "%")))) : [h("tbody", {}, h("tr", {}, h("td", { class: "dim" }, "No stock stands out.")))];
}

function profile(c, price) {
  if (!c.profile.length) return null;
  const W = 230, rh = 7, m = Math.max(1, ...c.profile.map(p => p[1] + p[2])), g = s("svg", { viewBox: `0 0 ${W} ${c.profile.length * rh}`, role: "img", "aria-label": "Volume traded at each price", class: "vp" });
  const near = c.profile.reduce((a, p) => Math.abs(p[0] - price) < Math.abs(a[0] - price) ? p : a);
  c.profile.forEach((p, i) => {
    const a = 180 * p[2] / m, b = 180 * p[1] / m, y = i * rh;
    if (a) g.append(s("rect", { x: 0, y, width: a, height: rh - 2, fill: "var(--up)" }));
    if (b) g.append(s("rect", { x: a + (a ? 1 : 0), y, width: b, height: rh - 2, fill: "var(--down)" }));
    if (p === near) g.append(s("text", { x: 188, y: y + 6 }, N1.format(price)));
    g.append(s("rect", { x: 0, y, width: W, height: rh, fill: "transparent", onmousemove: ev => tip(ev, `${N2.format(p[0])}\nBought ${N0.format(p[2])}\nSold   ${N0.format(p[1])}`), onmouseleave: untip }));
  });
  return g;
}

function drawFlow(f, v) {
  const by = Object.fromEntries(f.rows.map(r => [r.symbol, r]));
  put("flowsum", f.rows.length ? h("p", { style: "margin:0 0 12px" }, `Net buying in stocks worth ${pct(f.leaning[0])} of NIFTY, net selling in ${pct(f.leaning[1])}. Weighted push: `, h("strong", { class: cls(f.push5) }, (f.push5 > 0 ? "+" : f.push5 < 0 ? "−" : "") + pct(Math.abs(f.push5))), " of the usual trade", f.busy ? `, with activity at ${f.busy.toFixed(1)}× normal.` : ".") : none("Waiting for live trades in the 50 stocks."));
  put("buying", flowRows(f.rows.filter(r => r.score > 0).slice(0, 10))); put("selling", flowRows(f.rows.filter(r => r.score < 0).slice(-10).reverse()));
  $("flownote").textContent = "5 min and 30 min show rupees bought less rupees sold. Strength compares them with what normally trades in those minutes. A trade counts as buying when it meets the seller’s price and as selling when it meets the buyer’s price.";
  const mv = [...f.rows].sort((a, b) => Math.abs(b.points) - Math.abs(a.points)).slice(0, 14).sort((a, b) => b.points - a.points), mm = Math.max(1, ...mv.map(r => Math.abs(r.points)));
  put("movers", mv.length ? [mv.map(r => h("div", { class: "hb", title: `${sgn(r.points5, 1)} points in the last 5 minutes` }, pick(r.symbol), h("div", { class: "t" }, h("i", { style: `${r.points >= 0 ? "left:50%;border-radius:0 4px 4px 0" : "right:50%;border-radius:4px 0 0 4px"};width:${50 * Math.abs(r.points) / mm}%;background:var(${r.points >= 0 ? "--up" : "--down"})` })), h("span", {}, sgn(r.points, 1)))),
    h("p", { class: "note" }, `All 50 stocks together: ${sgn(f.points, 1)} points today, ${sgn(f.points5, 1)} in the last 5 minutes. ${v.price && v.prev_close ? `NIFTY itself has moved ${sgn(v.price - v.prev_close, 1)}. ` : ""}Points = index weight × price change.`)] : none("Waiting for stock prices."));
  const side = (list, cn) => list.map((k, i) => { const r = by[k], c = f.cards[k]; return h("div", { class: "stock " + cn }, h("h3", {}, h("span", {}, `${i + 1}. `, pick(k)), h("span", { class: cls(r.change) }, sgn(r.change) + "%")),
    kv(["Price", num(r.price)], ["Net orders today", cr(r.net_day)], ["Net shares", (r.delta < 0 ? "−" : "+") + N0.format(Math.abs(r.delta))], ["Futures", c.build_up || "–"], ["Open interest", c.oi === null ? "–" : sgn(c.oi, 1) + "%"], ["VWAP", r.vwap ? `${r.price > r.vwap ? "above" : "below"} ${num(r.vwap)}` : "–"],
      ["Block zone", r.block ? `${num(r.block.low)}–${num(r.block.high)}` : "none yet"], ["Support", num(c.support, N1)], ["Resistance", num(c.resistance, N1)]), profile(c, r.price)); });
  put("cards", f.top_buy.length || f.top_sell.length ? [side(f.top_buy, "long"), side(f.top_sell, "short")] : none("No stock stands out right now."));
  put("prints", f.prints.length ? f.prints.slice(0, 10).map(p => h("div", { class: "ev" }, h("span", { class: "dim" }, at(p.ts)), h("span", {}, h("strong", {}, p.symbol), h("span", { class: p.side > 0 ? "up" : "down" }, p.side > 0 ? " ▲ bought " : " ▼ sold "), cr(p.value).slice(1), ` at ${num(p.price)}`))) : none("None yet."));
}

const status = x => x.name === "closing_auction" ? "Paper only" : x.name.endsWith("_waited") ? "Followed only" : x.benched ? "Watch only" : x.name === "day_trend" ? "Trading" : ["swing", "step_scalp", "pullback", "momentum", "order_flow", "stock_block"].includes(x.name) ? (x.n < 30 ? "On trial, one lot" : "Trading if worth it") : "Trading if worth it";

function drawVol(v) {
  const f = v.forecast, i = v.implied;
  if (!f) return put("vol", none("Needs a few days of price history."));
  const cheap = i ? f / i : null, word = cheap === null ? "Waiting for option prices" : cheap >= 1.05 ? "Options look cheap" : cheap <= .95 ? "Options look dear" : "Options look fairly priced", top = Math.max(f, i || 0) * 1.05;
  const bar = (t, x, col) => h("div", { class: "vb" }, h("span", {}, t), h("div", {}, h("i", { style: `width:${100 * (x || 0) / top}%;background:var(${col})` })), h("strong", {}, x ? pct(x, 1) : "–"));
  put("vol", h("div", { class: "word" }, word), bar("Movement likely", f, "--up"), bar("Movement paid for", i, "--dim"),
    h("p", { class: "note" }, cheap === null ? "The option chain has not arrived yet." : cheap >= 1 ? "NIFTY is likely to move more than option prices assume, so time decay is easier to beat." : "Option prices assume more movement than is likely, so time decay eats most of a gain. The system trades only when the average result is still positive.",
      v.rest ? ` A normal move from now to the close is ±${N0.format(v.rest)} points.` : ""));
}

function drawOrderTest(t) {
  put("ordertest", t.windows ? [h("div", { class: "word" }, t.windows < 20 ? "Too early to say" : t.real >= .95 ? "Yes, so far" : t.real <= .5 ? "No sign of it" : "Not proven"),
    kv(["Stocks checked", N0.format(t.stocks)], ["Moved with their orders", `${pct(t.right / t.stocks, 1)}`], ["Average move with the orders", `${sgn(t.average, 3)} ranges`], ["Chance it is real", t.real === null ? "–" : pct(t.real)]),
    h("p", { class: "note" }, `Every 15 minutes: do stocks with net buying rise more than NIFTY explains, and stocks with net selling fall more? ${t.windows} rounds so far. A trade needs about 0.2 ranges to pay its costs.`)] : none("The first answer comes 15 to 30 minutes after the market opens."));
}

function drawScores(t) {
  put("scores", t.length ? table([["Setup"], ["Live results", 1], ["Won", 1], ["True rate likely", 1], ["Average result", 1], ["Chance it is real", 1], ["Status"]], t.map(x => h("tr", {}, h("td", {}, nm(x.name)), h("td", { class: "n" }, x.n), h("td", { class: "n" }, pct(x.wins / x.n)), h("td", { class: "n dim" }, `${pct(x.range[0])}–${pct(x.range[1])}`),
    h("td", { class: "n " + cls(x.avg) }, sgn(x.avg) + "R"), h("td", { class: "n" }, x.real === null ? "–" : pct(x.real)), h("td", {}, status(x))))) : [h("tbody", {}, h("tr", {}, h("td", { class: "dim" }, "No live results yet.")))]);
}

function draw(v) {
  if (v.loading) { $("label").textContent = v.label || "Loading"; return; }
  $("label").textContent = v.label; $("clock").textContent = v.clock; $("session").textContent = { open: "Market open", closed: "Market closed", holiday: "Holiday" }[v.session];
  $("price").textContent = num(v.price);
  if (v.price && v.prev_close) { const d = v.price - v.prev_close; $("chg").textContent = `${d > 0 ? "▲" : "▼"} ${sgn(d)} (${sgn(100 * d / v.prev_close)}%)`; $("chg").className = cls(d); }
  $("fut").textContent = (v.future ? `Future ${num(v.future, N1)}` : "") + (v.vix ? `  VIX ${num(v.vix, N1)}` : "");
  drawOdds(v.chance, v.pace, v.steps); drawVol(v.vol); drawOrderTest(v.ordertest); drawFlow(v.flow, v); drawScores(v.scores);
  $("banner").hidden = !v.halted; $("banner").textContent = v.halted ? `No new trades: ${v.halted}.` : "";
  $("stop").textContent = v.halted === "stopped by you" ? "Allow new trades" : "Stop new trades"; $("stop").dataset.on = v.halted === "stopped by you" ? "1" : "";
  if ($("symbol").options.length < 2 && v.stocks.length) { put("symbol", ["NIFTY", ...v.stocks.map(x => x.symbol).sort()].map(x => h("option", { value: x }, x))); $("symbol").value = sym; }

  put("open", v.open.length ? v.open.map(tradeCard) : none("No open trade."));
  put("ladder", v.ladder.length ? v.ladder.map(p => h("div", { class: "card" }, h("h3", {}, h("span", {}, `${p.setup} setup`), sidePill(p.side)), h("ol", { class: "steps" }, p.log.map(l => h("li", {}, l))),
    h("p", { class: "note" }, `${p.stage === "setup" ? "Waiting for the 15-minute candle to confirm" : "Waiting for a 5-minute entry"} until ${at(p.deadline)}`))) : none("No 1-hour or 30-minute setup in progress."));
  put("waiting", v.waiting.length ? v.waiting.map(w => h("div", { class: "card" }, h("h3", {}, h("span", {}, `${w.symbol}, ${nm(w.strategy).toLowerCase()}`), sidePill(w.side)), kv(["Entry", num(w.entry, N1)], ["Stop", num(w.stop, N1)], ["Target", num(w.target, N1)]))) : none("Nothing waiting."));

  drawFootprint(v);
  const c = v.chain;
  put("chain", c ? kv(["Put/call ratio", num(c.pcr)], ["Most call interest above", num(c.call_wall, N0)], ["Most put interest below", num(c.put_wall, N0)], ["Expected move to expiry", c.expected_move ? "±" + num(c.expected_move, N0) : "–"], ["Dealer gamma (estimate)", c.gamma_exposure === null ? "–" : `${sgn(c.gamma_exposure / 1e7, 0)} crore per 1%`], ["Quotes that do not add up", c.parity_flags.length ? c.parity_flags.map(k => N0.format(k)).join(", ") : "none"]) : none("Waiting for the option chain."));

  const st = v.stats;
  put("tiles", [["Net result", h("span", { class: cls(st.net), style: "font-size:inherit" }, rs(st.net))], ["Capital", rs(st.cash)], ["Won", st.trades ? `${pct(st.wins / st.trades)}` : "–"], ["Trades", st.trades], ["Charges paid", rs(st.costs)]].map(([t, x]) => h("div", {}, h("b", {}, x), h("span", {}, t === "Won" && st.trades ? `Won (true rate likely ${pct(st.range[0])} to ${pct(st.range[1])})` : t))));
  drawEquity(v.equity);
  put("per", st.per.length ? table([["Strategy"], ["Trades", 1], ["Won", 1], ["Net", 1]], st.per.map(p => h("tr", {}, h("td", {}, nm(p.name), p.name === "closing_auction" && h("span", { class: "dim" }, " (paper only)")), h("td", { class: "n" }, p.n), h("td", { class: "n" }, pct(p.wins / p.n)), h("td", { class: "n " + cls(p.net) }, rs(p.net))))) : []);
  put("gate", v.gate.map(g => h("div", { class: "check" }, h("span", { class: g.passed ? "good" : "dim" }, g.passed ? "✓" : "○"), h("span", {}, g.name, h("small", {}, `needs ${g.need}`)), h("strong", {}, g.have))), h("p", { class: "note" }, "Counts paper trades only. Real orders cannot be sent until every line passes and you turn them on in .env."));

  const b = v.breadth;
  put("breadth", b ? [h("div", { class: "split" }, h("div", { style: `flex:${b.up};background:var(--up)` }), h("div", { style: `flex:${Math.max(0, 1 - b.up - b.down)};background:var(--track)` }), h("div", { style: `flex:${b.down};background:var(--down)` })),
    h("p", { class: "note", style: "margin:0 0 10px" }, `▲ ${pct(b.up)} of index weight pushing up, ▼ ${pct(b.down)} pushing down. ${b.advancers} stocks up and ${b.decliners} down since the open. The five largest movers supply ${pct(b.concentration)} of the move.`)] : none("Waiting for stock prices."));
  put("stocks", table([["Stock"], ["Weight", 1], ["Price", 1], ["Change", 1], ["From 52-week high", 1], ["Strength", 1], ["15m trend"], ["Futures interest"]], v.stocks.map(x => h("tr", {}, h("td", {}, h("strong", {}, x.symbol), " ", h("span", { class: "dim" }, x.sector)), h("td", { class: "n" }, x.weight.toFixed(2) + "%"),
    h("td", { class: "n" }, num(x.last)), h("td", { class: "n " + cls(x.change) }, x.change === null ? "–" : sgn(x.change) + "%"), h("td", { class: "n" }, x.below_high === null ? "–" : sgn(x.below_high, 1) + "%"), h("td", { class: "n" }, x.conviction), h("td", {}, trend(x.trend)), h("td", { class: "dim" }, x.build_up || "–")))));
  if (b) { const m = Math.max(.2, ...b.sectors.map(x => Math.abs(x[1]))); put("sectors", b.sectors.map(([k, x]) => h("div", { class: "hb" }, h("span", {}, k), h("div", { class: "t" }, h("i", { style: `${x >= 0 ? "left:50%;border-radius:0 4px 4px 0" : "right:50%;border-radius:4px 0 0 4px"};width:${50 * Math.abs(x) / m}%;background:var(${x >= 0 ? "--up" : "--down"})` })), h("span", {}, sgn(x) + "%")))); }

  put("trades", v.trades.length ? table([["When"], ["Contract"], ["Strategy"], ["Lots", 1], ["Premium", 1], ["Closed by"], ["Charges", 1], ["Net", 1]], v.trades.map(t => h("tr", {}, h("td", {}, `${day(t.entry_ts)} ${at(t.entry_ts)}–${at(t.exit_ts)}`), h("td", {}, t.contract), h("td", {}, nm(t.strategy)), h("td", { class: "n" }, t.lots), h("td", { class: "n" }, `${num(t.premium_in)} → ${num(t.premium_out)}`), h("td", {}, t.reason), h("td", { class: "n" }, rs(t.costs)), h("td", { class: "n " + cls(t.net) }, rs(t.net))))) : [h("tbody", {}, h("tr", {}, h("td", { class: "dim" }, "No closed trades yet.")))]);
  const word = { idea: "Setup found", skip: "Not taken", open: "Opened", close: "Closed", error: "Error", alert: "Alert", hold: "Overnight" };
  put("events", v.events.map(e => h("div", { class: "ev" }, h("span", { class: "dim" }, at(e.ts)), h("span", {}, h("strong", {}, word[e.kind] || e.kind), ` ${e.contract || e.symbol || ""}${e.side && !e.contract ? (e.side === "LONG" ? " long" : " short") : ""}${e.strategy ? ", " + nm(e.strategy).toLowerCase() : ""}`, e.why || e.reason ? h("span", { class: "dim" }, `: ${e.why || e.reason}`) : "", e.net !== null && e.net !== undefined && e.kind === "close" ? h("span", { class: cls(e.net) }, ` ${rs(e.net)}`) : ""))));
  put("news", v.news.length ? v.news.map(n => h("div", { class: "ev" }, h("span", { class: "dim" }, at(n.seen)), h("span", {}, n.title, h("span", { class: "dim" }, ` ${n.symbols.join(", ")}, ${n.source}, score ${sgn(n.score)}`)))) : none("No news matched the 50 stocks or the index."));
  put("status", Object.entries(v.status).map(([k, x]) => h("div", { class: "ev", style: "grid-template-columns:140px 1fr" }, h("span", { class: "dim" }, k), h("span", {}, x))));

  const a = v.approval, o = v.hold; $("approval").hidden = !a && !o;
  if (o && !a) put("approval", h("h2", { id: "ap-title" }, "Hold this trade overnight?"),
    h("p", { class: "note" }, `It is ${o.ahead} stop distances ahead and ${N0.format(o.to_go)} points from its target. The 1-hour trend is still ${o.trends["1h"]}, the 4-hour trend ${o.trends["4h"]}. Without your answer it is closed at ${at(o.until)}.`),
    kv(["Option", o.contract], ["Result now", rs(o.net)], ["Expires", o.expiry], ["Would stay until", `${o.next_day}, 3:20 PM`], ["Answer within", Math.max(0, Math.round((o.until - v.now) / 60)) + " min"]),
    h("p", { class: "note" }, "Bad news after the close can open the market beyond the stop, so the loss can be larger than planned. The option also loses time value overnight.", o.bad_news.length ? ` News against it today: ${o.bad_news.join("; ")}.` : ""),
    h("div", { class: "acts" }, h("button", { onclick: () => post(`/api/hold/${o.id}?yes=true`).then(loop) }, "Hold overnight"), h("button", { onclick: () => post(`/api/hold/${o.id}?yes=false`).then(loop) }, "Close today")));
  if (a) put("approval", h("h2", { id: "ap-title" }, "Send this real order?"), kv(["Buy", a.contract], ["Quantity", `${a.qty} units`], ["Limit price", num(a.premium_in)], ["Cost", rs(a.premium_in * a.qty)], ["Loss at stop", rs(a.planned_loss)], ["Answer within", Math.max(0, Math.round(a.until - Date.now() / 1000)) + " s"]),
    h("div", { class: "acts" }, h("button", { onclick: () => post(`/api/approve/${a.id}?yes=true`) }, "Send order"), h("button", { onclick: () => post(`/api/approve/${a.id}?yes=false`) }, "Skip")));
}

const TITLE = document.title;
let asked = null, turn = 0;
function call(o) {                              // a question with a deadline must also reach a tab in the background
  document.title = o ? "❗ Hold overnight? " + TITLE : TITLE;
  if (o && asked !== o.id && "Notification" in window && Notification.permission === "granted") new Notification("Hold this trade overnight?", { body: `${o.contract}, ${rs(o.net)}. Without an answer it is closed at ${at(o.until)}.` });
  asked = o ? o.id : null;
}
document.addEventListener("click", () => { if ("Notification" in window && Notification.permission === "default") Notification.requestPermission(); }, { once: true });

async function loop() {
  if (busy) return;
  if (document.hidden) { if (turn++ % 10 === 0) try { call((await (await fetch("/api/state")).json()).hold); } catch { /* shown when the tab is open again */ } return; }
  busy = true;
  try {
    const v = await (await fetch("/api/state")).json();
    draw(v); call(v.hold);
    if (!v.loading) { const r = await (await fetch(`/api/symbol/${encodeURIComponent(sym)}?tf=${tf}`)).json(); if (r.chart) { drawTimeframes(r.timeframes); drawChart(r.chart, r.timeframes.find(x => x.tf === tf)); } }
  } catch (e) { $("banner").hidden = false; $("banner").textContent = "The dashboard lost contact with the program. Check the terminal window."; console.error(e); }
  busy = false;
}
const tabs = () => put("tfs", TFS.map(t => h("button", { "aria-pressed": t === tf, onclick: () => { tf = t; tabs(); loop(); } }, t)));
tabs();
put("symbol", h("option", { value: "NIFTY" }, "NIFTY"));
$("symbol").onchange = e => { sym = e.target.value; loop(); };
$("stop").onclick = () => post($("stop").dataset.on ? "/api/resume" : "/api/stop").then(loop);
$("close").onclick = () => { if (confirm("Close every open trade now?")) post("/api/close-all").then(loop); };
setInterval(loop, 1000); loop();
