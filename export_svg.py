#!/usr/bin/env python3
"""Convert a built stack-diagram HTML file into a pure, self-contained SVG.

Usage:
  python3 export_svg.py IN.html OUT.svg
"""
import html
import pathlib
import re
import sys
from playwright.sync_api import sync_playwright

EXTRACTOR_JS = r"""() => {
  const canvas = document.querySelector('.canvas');
  if (!canvas) throw new Error('Missing .canvas');
  const cr = canvas.getBoundingClientRect();

  // Convert any CSS color (including oklch) to standard #rrggbb or rgba(...)
  const tmpCanvas = document.createElement('canvas');
  tmpCanvas.width = 1; tmpCanvas.height = 1;
  const ctx = tmpCanvas.getContext('2d', { willReadFrequently: true });
  function toRgba(cssColor) {
    if (!cssColor || cssColor === 'none' || cssColor === 'transparent') return null;
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = 'rgba(0,0,0,0)';
    ctx.fillStyle = cssColor;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    if (a === 0) return 'none';
    if (a === 255) return `rgb(${r},${g},${b})`;
    return `rgba(${r},${g},${b},${(a / 255).toFixed(3)})`;
  }

  function rel(rect) {
    return {
      x: +(rect.left - cr.left).toFixed(2),
      y: +(rect.top - cr.top).toFixed(2),
      w: +rect.width.toFixed(2),
      h: +rect.height.toFixed(2),
    };
  }

  function isVisibleImg(img) {
    const cs = getComputedStyle(img);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && img.getBoundingClientRect().width > 0;
  }

  function fontInfo(el) {
    const cs = getComputedStyle(el);
    return {
      family: cs.fontFamily,
      size: parseFloat(cs.fontSize),
      weight: cs.fontWeight,
      letterSpacing: cs.letterSpacing === 'normal' ? '0' : cs.letterSpacing,
      color: toRgba(cs.color),
    };
  }

  // Extract baseline y via Range on text node
  function textBaselineY(el) {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const node = walker.nextNode();
    if (node) {
      const range = document.createRange();
      range.selectNodeContents(node);
      const r = range.getBoundingClientRect();
      if (r.height > 0) {
        return +(r.top - cr.top + r.height * 0.78).toFixed(2);
      }
    }
    const r = el.getBoundingClientRect();
    return +(r.top - cr.top + r.height * 0.76).toFixed(2);
  }

  const csCanvas = getComputedStyle(canvas);
  const hasGrid = csCanvas.backgroundImage && csCanvas.backgroundImage !== 'none';
  const bgColor = toRgba(csCanvas.backgroundColor) || 'rgb(255,255,255)';

  // Extract rule color from CSS variable if grid exists
  let gridColor = 'rgb(235,237,242)';
  if (hasGrid) {
    const probe = document.createElement('div');
    probe.style.color = 'var(--color-rule)';
    canvas.appendChild(probe);
    gridColor = toRgba(getComputedStyle(probe).color) || gridColor;
    probe.remove();
  }

  // Extract @font-face declarations
  const styleText = Array.from(document.querySelectorAll('style')).map(s => s.textContent).join('\n');
  const fontFaces = styleText.match(/@font-face\s*\{[^}]*\}/g) || [];

  // Groups
  const groups = Array.from(canvas.querySelectorAll('.group')).map(g => {
    const cs = getComputedStyle(g);
    const box = rel(g.getBoundingClientRect());
    const radius = parseFloat(cs.borderTopLeftRadius) || 0;
    const strokeW = parseFloat(cs.borderTopWidth) || 0;
    const stroke = strokeW > 0 ? toRgba(cs.borderTopColor) : null;
    const fill = toRgba(cs.backgroundColor);
    const dashed = cs.borderTopStyle === 'dashed';

    let label = null;
    const gl = g.querySelector('.g-label');
    if (gl) {
      const lf = fontInfo(gl);
      const imgs = Array.from(gl.querySelectorAll('img')).filter(isVisibleImg).map(img => ({
        ...rel(img.getBoundingClientRect()),
        src: img.src,
      }));
      const dotEl = gl.querySelector('.dot');
      let dot = null;
      if (dotEl) {
        const db = rel(dotEl.getBoundingClientRect());
        dot = { cx: +(db.x + db.w / 2).toFixed(2), cy: +(db.y + db.h / 2).toFixed(2), r: +(db.w / 2).toFixed(2), fill: toRgba(getComputedStyle(dotEl).backgroundColor) };
      }
      // Text node inside .g-label
      const txtNode = Array.from(gl.childNodes).find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
      let txt = null;
      if (txtNode) {
        const range = document.createRange();
        range.selectNodeContents(txtNode);
        const tr = range.getBoundingClientRect();
        txt = {
          text: txtNode.textContent.trim(),
          x: +(tr.left - cr.left).toFixed(2),
          y: +(tr.top - cr.top + tr.height * 0.78).toFixed(2),
          ...lf,
        };
      }
      label = { imgs, dot, txt };
    }
    return { box, radius, strokeW, stroke, fill, dashed, label };
  });

  // Rate limiter cards (.rl-card)
  const rlCards = Array.from(canvas.querySelectorAll('.rl-card')).map(card => {
    const cs = getComputedStyle(card);
    const box = rel(card.getBoundingClientRect());
    const radius = parseFloat(cs.borderTopLeftRadius) || 8;
    const strokeW = parseFloat(cs.borderTopWidth) || 1.5;
    const stroke = toRgba(cs.borderTopColor);
    const fill = toRgba(cs.backgroundColor);

    const topEl = card.querySelector('.rl-top');
    let topDot = null, topTxt = null;
    if (topEl) {
      const dotEl = topEl.querySelector('.dot');
      if (dotEl) {
        const db = rel(dotEl.getBoundingClientRect());
        topDot = { cx: +(db.x + db.w / 2).toFixed(2), cy: +(db.y + db.h / 2).toFixed(2), r: +(db.w / 2).toFixed(2), fill: toRgba(getComputedStyle(dotEl).backgroundColor) };
      }
      const txtNode = Array.from(topEl.childNodes).find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
      if (txtNode) {
        const range = document.createRange();
        range.selectNodeContents(txtNode);
        const tr = range.getBoundingClientRect();
        topTxt = {
          text: txtNode.textContent.trim(),
          x: +(tr.left - cr.left).toFixed(2),
          y: +(tr.top - cr.top + tr.height * 0.78).toFixed(2),
          ...fontInfo(topEl),
        };
      }
    }

    const valEl = card.querySelector('.rl-val');
    let valImg = null, valTxt = null;
    if (valEl) {
      const img = valEl.querySelector('img');
      if (img && isVisibleImg(img)) {
        valImg = { ...rel(img.getBoundingClientRect()), src: img.src };
      }
      const txtNode = Array.from(valEl.childNodes).find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
      if (txtNode) {
        const range = document.createRange();
        range.selectNodeContents(txtNode);
        const tr = range.getBoundingClientRect();
        valTxt = {
          text: txtNode.textContent.trim(),
          x: +(tr.left - cr.left).toFixed(2),
          y: +(tr.top - cr.top + tr.height * 0.78).toFixed(2),
          ...fontInfo(valEl),
        };
      }
    }

    return { box, radius, strokeW, stroke, fill, topDot, topTxt, valImg, valTxt };
  });

  // Edges (paths + texts inside svg.edges)
  const edgesSvg = canvas.querySelector('svg.edges');
  const paths = [];
  const edgeTexts = [];
  if (edgesSvg) {
    for (const p of edgesSvg.querySelectorAll('path')) {
      if (p.closest('defs')) continue;
      const cs = getComputedStyle(p);
      const da = cs.strokeDasharray;
      paths.push({
        d: p.getAttribute('d'),
        stroke: toRgba(cs.stroke) || 'rgb(0,0,0)',
        strokeWidth: parseFloat(cs.strokeWidth) || 1.6,
        dasharray: (da && da !== 'none') ? da : null,
        markerEnd: p.getAttribute('marker-end') || null,
      });
    }
    for (const t of edgesSvg.querySelectorAll('text')) {
      const cs = getComputedStyle(t);
      edgeTexts.push({
        text: t.textContent,
        x: parseFloat(t.getAttribute('x')),
        y: parseFloat(t.getAttribute('y')),
        anchor: t.getAttribute('text-anchor') || 'start',
        fill: toRgba(cs.fill) || 'rgb(0,0,0)',
        halo: toRgba(cs.stroke) || bgColor,
        haloWidth: parseFloat(cs.strokeWidth) || 4,
        family: cs.fontFamily,
        size: parseFloat(cs.fontSize),
        weight: cs.fontWeight,
        letterSpacing: cs.letterSpacing === 'normal' ? '0' : cs.letterSpacing,
      });
    }
  }

  // Nodes
  const nodes = Array.from(canvas.querySelectorAll('.node')).map(n => {
    const tileEl = n.querySelector('.tile');
    let tile = null;
    if (tileEl) {
      const cs = getComputedStyle(tileEl);
      const isBare = tileEl.classList.contains('bare');
      const box = rel(tileEl.getBoundingClientRect());
      const imgs = Array.from(tileEl.querySelectorAll('img')).filter(isVisibleImg).map(img => ({
        ...rel(img.getBoundingClientRect()),
        src: img.src,
      }));
      tile = {
        isBare,
        box,
        radius: parseFloat(cs.borderTopLeftRadius) || 12,
        fill: isBare ? null : toRgba(cs.backgroundColor),
        stroke: isBare ? null : toRgba(cs.borderTopColor),
        strokeW: isBare ? 0 : (parseFloat(cs.borderTopWidth) || 1),
        imgs,
      };
    }

    function extractLabel(sel) {
      const el = n.querySelector(sel);
      if (!el) return null;
      const span = el.querySelector('span') || el;
      const sBox = rel(span.getBoundingClientRect());
      const fi = fontInfo(el);
      const veil = toRgba(getComputedStyle(span).backgroundColor);
      const rect = el.getBoundingClientRect();
      const cx = +((rect.left - cr.left) + rect.width / 2).toFixed(2);
      const by = textBaselineY(span);
      return { text: el.textContent.trim(), cx, y: by, sBox, veil, ...fi };
    }

    return {
      tile,
      name: extractLabel('.name'),
      role: extractLabel('.role'),
    };
  });

  // In-canvas legend (.canvas-legend)
  let legend = null;
  const legEl = canvas.querySelector('.canvas-legend');
  if (legEl) {
    const cs = getComputedStyle(legEl);
    const box = rel(legEl.getBoundingClientRect());
    const radius = parseFloat(cs.borderTopLeftRadius) || 12;
    const fill = toRgba(cs.backgroundColor) || bgColor;
    const stroke = toRgba(cs.borderTopColor);
    const strokeW = parseFloat(cs.borderTopWidth) || 1;

    const items = [];
    for (const titleEl of legEl.querySelectorAll('.cl-title')) {
      const tb = rel(titleEl.getBoundingClientRect());
      items.push({
        kind: 'text',
        text: titleEl.textContent.trim().toUpperCase(),
        x: tb.x,
        y: textBaselineY(titleEl),
        ...fontInfo(titleEl),
      });
    }
    for (const itemEl of legEl.querySelectorAll('.cl-item')) {
      const sw = itemEl.querySelector('.sw');
      if (sw) {
        const sb = rel(sw.getBoundingClientRect());
        const scs = getComputedStyle(sw);
        items.push({
          kind: 'line',
          x1: sb.x,
          x2: +(sb.x + sb.w).toFixed(2),
          y: +(sb.y + sb.h / 2).toFixed(2),
          stroke: toRgba(scs.borderTopColor),
          strokeWidth: parseFloat(scs.borderTopWidth) || 2,
          dashed: scs.borderTopStyle === 'dashed',
        });
      }
      const swBox = itemEl.querySelector('.sw-box');
      if (swBox) {
        const bb = rel(swBox.getBoundingClientRect());
        const bcs = getComputedStyle(swBox);
        items.push({
          kind: 'rect',
          ...bb,
          radius: parseFloat(bcs.borderTopLeftRadius) || 3,
          fill: toRgba(bcs.backgroundColor),
          stroke: toRgba(bcs.borderTopColor),
          strokeWidth: parseFloat(bcs.borderTopWidth) || 1.5,
        });
      }
      const badge = itemEl.querySelector('.num-badge');
      if (badge) {
        const bb = rel(badge.getBoundingClientRect());
        const bcs = getComputedStyle(badge);
        items.push({
          kind: 'badge',
          ...bb,
          radius: parseFloat(bcs.borderTopLeftRadius) || 5,
          fill: toRgba(bcs.backgroundColor),
          stroke: toRgba(bcs.borderTopColor),
          strokeWidth: parseFloat(bcs.borderTopWidth) || 1,
          text: badge.textContent.trim(),
          cx: +(bb.x + bb.w / 2).toFixed(2),
          ty: textBaselineY(badge),
          ...fontInfo(badge),
        });
      }
      const txtNode = Array.from(itemEl.childNodes).find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
      if (txtNode) {
        const range = document.createRange();
        range.selectNodeContents(txtNode);
        const tr = range.getBoundingClientRect();
        items.push({
          kind: 'text',
          text: txtNode.textContent.trim(),
          x: +(tr.left - cr.left).toFixed(2),
          y: +(tr.top - cr.top + tr.height * 0.78).toFixed(2),
          ...fontInfo(itemEl),
        });
      }
    }
    legend = { box, radius, fill, stroke, strokeW, items };
  }

  return {
    width: Math.round(cr.width),
    height: Math.round(cr.height),
    bgColor,
    hasGrid,
    gridColor,
    fontFaces,
    groups,
    rlCards,
    paths,
    edgeTexts,
    nodes,
    legend,
  };
}"""


def esc(s):
    return html.escape(str(s), quote=True)


def build_svg(data: dict) -> str:
    w, h = data["width"], data["height"]
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
    ]

    # Style / @font-face
    if data["fontFaces"]:
        out.append("  <style>")
        for ff in data["fontFaces"]:
            out.append(f"    {ff}")
        out.append("  </style>")

    # Defs: optional grid pattern + explicit color markers
    out.append("  <defs>")
    if data["hasGrid"]:
        out.append(
            f'    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">\n'
            f'      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="{esc(data["gridColor"])}" stroke-width="1"/>\n'
            f'    </pattern>'
        )

    marker_map = {}
    def get_marker_id(marker_attr: str, stroke_color: str) -> str:
        if not marker_attr:
            return ""
        m = re.search(r"#([A-Za-z0-9_-]+)", marker_attr)
        if not m:
            return ""
        kind = m.group(1)  # "ar" or "open"
        key = (kind, stroke_color)
        if key not in marker_map:
            idx = len(marker_map)
            mid = f"{kind}-{idx}"
            marker_map[key] = mid
            if kind == "ar":
                out.append(
                    f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" '
                    f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
                    f'      <path d="M0 0 L10 5 L0 10 z" fill="{esc(stroke_color)}"/>\n'
                    f'    </marker>'
                )
            else:
                out.append(
                    f'    <marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" '
                    f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
                    f'      <path d="M1 1 L9 5 L1 9" fill="none" stroke="{esc(stroke_color)}" stroke-width="1.5"/>\n'
                    f'    </marker>'
                )
        return marker_map[key]

    # Pre-register markers for all paths
    for p in data["paths"]:
        p["_mid"] = get_marker_id(p["markerEnd"], p["stroke"])

    out.append("  </defs>")

    # 1. Background
    out.append(f'  <rect width="{w}" height="{h}" fill="{esc(data["bgColor"])}"/>')
    if data["hasGrid"]:
        out.append(f'  <rect width="{w}" height="{h}" fill="url(#grid)"/>')

    # 2. Groups
    out.append('  <g id="groups">')
    for g in data["groups"]:
        b = g["box"]
        fill = g["fill"] or "none"
        stroke = g["stroke"] or "none"
        da = ' stroke-dasharray="5 4"' if g["dashed"] else ""
        rx = f' rx="{g["radius"]}"' if g["radius"] > 0 else ""
        sw = f' stroke-width="{g["strokeW"]}"' if g["strokeW"] > 0 else ""
        out.append(
            f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}"{rx} '
            f'fill="{esc(fill)}" stroke="{esc(stroke)}"{sw}{da}/>'
        )
        lbl = g.get("label")
        if lbl:
            for im in lbl["imgs"]:
                out.append(
                    f'    <image x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                    f'href="{esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
            if lbl["dot"]:
                d = lbl["dot"]
                out.append(f'    <circle cx="{d["cx"]}" cy="{d["cy"]}" r="{d["r"]}" fill="{esc(d["fill"])}"/>')
            if lbl["txt"]:
                t = lbl["txt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{esc(t["color"])}" '
                    f'font-family="{esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{esc(t["weight"])}" letter-spacing="{esc(t["letterSpacing"])}">'
                    f'{esc(t["text"])}</text>'
                )
    out.append("  </g>")

    # 3. Rate limiter cards (.rl-card)
    if data["rlCards"]:
        out.append('  <g id="rate-limiter-cards">')
        for c in data["rlCards"]:
            b = c["box"]
            out.append(
                f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="{c["radius"]}" '
                f'fill="{esc(c["fill"])}" stroke="{esc(c["stroke"])}" stroke-width="{c["strokeW"]}"/>'
            )
            if c["topDot"]:
                d = c["topDot"]
                out.append(f'    <circle cx="{d["cx"]}" cy="{d["cy"]}" r="{d["r"]}" fill="{esc(d["fill"])}"/>')
            if c["topTxt"]:
                t = c["topTxt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{esc(t["color"])}" '
                    f'font-family="{esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{esc(t["weight"])}" letter-spacing="{esc(t["letterSpacing"])}">'
                    f'{esc(t["text"])}</text>'
                )
            if c["valImg"]:
                im = c["valImg"]
                out.append(
                    f'    <image x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                    f'href="{esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
            if c["valTxt"]:
                t = c["valTxt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{esc(t["color"])}" '
                    f'font-family="{esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{esc(t["weight"])}" letter-spacing="{esc(t["letterSpacing"])}">'
                    f'{esc(t["text"])}</text>'
                )
        out.append("  </g>")

    # 4. Edges
    out.append('  <g id="edges">')
    for p in data["paths"]:
        da = f' stroke-dasharray="{esc(p["dasharray"])}"' if p["dasharray"] else ""
        mk = f' marker-end="url(#{p["_mid"]})"' if p["_mid"] else ""
        out.append(
            f'    <path d="{esc(p["d"])}" fill="none" stroke="{esc(p["stroke"])}" '
            f'stroke-width="{p["strokeWidth"]}"{da}{mk}/>'
        )
    for t in data["edgeTexts"]:
        out.append(
            f'    <text x="{t["x"]}" y="{t["y"]}" text-anchor="{esc(t["anchor"])}" '
            f'fill="{esc(t["fill"])}" stroke="{esc(t["halo"])}" stroke-width="{t["haloWidth"]}" '
            f'stroke-linejoin="round" paint-order="stroke" '
            f'font-family="{esc(t["family"])}" font-size="{t["size"]}" '
            f'font-weight="{esc(t["weight"])}" letter-spacing="{esc(t["letterSpacing"])}">'
            f'{esc(t["text"])}</text>'
        )
    out.append("  </g>")

    # 5. Nodes
    out.append('  <g id="nodes">')
    for n in data["nodes"]:
        tile = n["tile"]
        if tile:
            if not tile["isBare"]:
                b = tile["box"]
                out.append(
                    f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="{tile["radius"]}" '
                    f'fill="{esc(tile["fill"])}" stroke="{esc(tile["stroke"])}" stroke-width="{tile["strokeW"]}"/>'
                )
            for im in tile["imgs"]:
                out.append(
                    f'    <image x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                    f'href="{esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
        for lbl in (n["name"], n["role"]):
            if not lbl:
                continue
            sb = lbl["sBox"]
            if lbl["veil"] and lbl["veil"] != "none":
                out.append(
                    f'    <rect x="{sb["x"]}" y="{sb["y"]}" width="{sb["w"]}" height="{sb["h"]}" rx="3" '
                    f'fill="{esc(lbl["veil"])}"/>'
                )
            out.append(
                f'    <text x="{lbl["cx"]}" y="{lbl["y"]}" text-anchor="middle" '
                f'fill="{esc(lbl["color"])}" font-family="{esc(lbl["family"])}" '
                f'font-size="{lbl["size"]}" font-weight="{esc(lbl["weight"])}" '
                f'letter-spacing="{esc(lbl["letterSpacing"])}">{esc(lbl["text"])}</text>'
            )
    out.append("  </g>")

    # 6. Legend
    leg = data["legend"]
    if leg:
        b = leg["box"]
        out.append('  <g id="legend">')
        out.append(
            f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="{leg["radius"]}" '
            f'fill="{esc(leg["fill"])}" stroke="{esc(leg["stroke"])}" stroke-width="{leg["strokeW"]}"/>'
        )
        for it in leg["items"]:
            k = it["kind"]
            if k == "line":
                da = ' stroke-dasharray="6 4"' if it["dashed"] else ""
                out.append(
                    f'    <line x1="{it["x1"]}" y1="{it["y"]}" x2="{it["x2"]}" y2="{it["y"]}" '
                    f'stroke="{esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"{da}/>'
                )
            elif k == "rect":
                out.append(
                    f'    <rect x="{it["x"]}" y="{it["y"]}" width="{it["w"]}" height="{it["h"]}" rx="{it["radius"]}" '
                    f'fill="{esc(it["fill"])}" stroke="{esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"/>'
                )
            elif k == "badge":
                out.append(
                    f'    <rect x="{it["x"]}" y="{it["y"]}" width="{it["w"]}" height="{it["h"]}" rx="{it["radius"]}" '
                    f'fill="{esc(it["fill"])}" stroke="{esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"/>'
                )
                out.append(
                    f'    <text x="{it["cx"]}" y="{it["ty"]}" text-anchor="middle" '
                    f'fill="{esc(it["color"])}" font-family="{esc(it["family"])}" '
                    f'font-size="{it["size"]}" font-weight="{esc(it["weight"])}">{esc(it["text"])}</text>'
                )
            elif k == "text":
                out.append(
                    f'    <text x="{it["x"]}" y="{it["y"]}" fill="{esc(it["color"])}" '
                    f'font-family="{esc(it["family"])}" font-size="{it["size"]}" '
                    f'font-weight="{esc(it["weight"])}" letter-spacing="{esc(it["letterSpacing"])}">'
                    f'{esc(it["text"])}</text>'
                )
        out.append("  </g>")

    out.append("</svg>\n")
    return "\n".join(out)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    src = pathlib.Path(sys.argv[1]).resolve()
    out = pathlib.Path(sys.argv[2]).resolve()

    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox", "--font-render-hinting=none"])
        page = b.new_page(viewport={"width": 1800, "height": 1100}, device_scale_factor=2)
        page.goto(src.as_uri())
        page.evaluate("document.documentElement.removeAttribute('data-theme')")
        page.wait_for_timeout(800)
        data = page.evaluate(EXTRACTOR_JS)
        b.close()

    svg_text = build_svg(data)
    out.write_text(svg_text, encoding="utf-8")
    print(f"exported {out} ({len(svg_text) // 1024} KB, {data['width']}x{data['height']})")


if __name__ == "__main__":
    main()
