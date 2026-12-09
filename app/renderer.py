"""Single-session Playwright renderer producing light/dark PNGs and pure vector SVGs."""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

SQUARE_CORNERS = (
    ".scroller{border-radius:0!important;border:none!important;background:transparent!important}"
    "html,body,.canvas{border-radius:0!important;background:transparent!important;background-image:none!important}"
    ".el{stroke:none!important;stroke-width:0!important}"
    ".node .name span,.node .role span{background:transparent!important;backdrop-filter:none!important}"
)

EXTRACTOR_JS = r"""() => {
  const canvas = document.querySelector('.canvas');
  if (!canvas) throw new Error('Missing .canvas');
  const cr = canvas.getBoundingClientRect();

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

  let gridColor = 'rgb(235,237,242)';
  if (hasGrid) {
    const probe = document.createElement('div');
    probe.style.color = 'var(--color-rule)';
    canvas.appendChild(probe);
    gridColor = toRgba(getComputedStyle(probe).color) || gridColor;
    probe.remove();
  }

  const styleText = Array.from(document.querySelectorAll('style')).map(s => s.textContent).join('\n');
  const fontFaces = styleText.match(/@font-face\s*\{[^}]*\}/g) || [];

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
      const imgs = Array.from(gl.querySelectorAll('img')).filter(isVisibleImg).map(img => {
        const ics = getComputedStyle(img);
        const outerBox = rel(img.getBoundingClientRect());
        const pad = parseFloat(ics.paddingTop) || 0;
        const plateBg = toRgba(ics.backgroundColor);
        const plateRadius = parseFloat(ics.borderTopLeftRadius) || 0;
        return {
          ...outerBox,
          innerX: +(outerBox.x + pad).toFixed(2),
          innerY: +(outerBox.y + pad).toFixed(2),
          innerW: +(Math.max(1, outerBox.w - pad * 2)).toFixed(2),
          innerH: +(Math.max(1, outerBox.h - pad * 2)).toFixed(2),
          plateBg: (plateBg && plateBg !== 'none') ? plateBg : null,
          plateRadius,
          src: img.src,
        };
      });
      const dotEl = gl.querySelector('.dot');
      let dot = null;
      if (dotEl) {
        const db = rel(dotEl.getBoundingClientRect());
        dot = { cx: +(db.x + db.w / 2).toFixed(2), cy: +(db.y + db.h / 2).toFixed(2), r: +(db.w / 2).toFixed(2), fill: toRgba(getComputedStyle(dotEl).backgroundColor) };
      }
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
      const fi = fontInfo(el);
      const veil = toRgba(getComputedStyle(span).backgroundColor);
      const rect = el.getBoundingClientRect();
      const cx = +((rect.left - cr.left) + rect.width / 2).toFixed(2);

      // Detect line fragments so wrapped 2-line names render cleanly in SVG
      const lines = [];
      const walker = document.createTreeWalker(span, NodeFilter.SHOW_TEXT);
      const textNode = walker.nextNode();
      if (textNode && textNode.textContent.trim()) {
        const text = textNode.textContent;
        const clientRects = Array.from(span.getClientRects()).filter(r => r.width > 0 && r.height > 0);
        if (clientRects.length > 1) {
          // Split characters by line rect top
          let currentLine = '';
          let currentTop = null;
          let currentRect = null;
          for (let i = 0; i < text.length; i++) {
            const r = document.createRange();
            r.setStart(textNode, i);
            r.setEnd(textNode, i + 1);
            const crChar = r.getBoundingClientRect();
            if (currentTop === null || Math.abs(crChar.top - currentTop) < 4) {
              currentLine += text[i];
              if (currentTop === null) {
                currentTop = crChar.top;
                currentRect = crChar;
              }
            } else {
              if (currentLine.trim()) {
                lines.push({
                  text: currentLine.trim(),
                  y: +(currentRect.top - cr.top + currentRect.height * 0.78).toFixed(2),
                });
              }
              currentLine = text[i];
              currentTop = crChar.top;
              currentRect = crChar;
            }
          }
          if (currentLine.trim() && currentRect) {
            lines.push({
              text: currentLine.trim(),
              y: +(currentRect.top - cr.top + currentRect.height * 0.78).toFixed(2),
            });
          }
        }
      }

      if (lines.length === 0) {
        lines.push({ text: el.textContent.trim(), y: textBaselineY(span) });
      }
      const sBox = rel(span.getBoundingClientRect());
      return { text: el.textContent.trim(), cx, lines, sBox, veil, ...fi };
    }

    return {
      tile,
      name: extractLabel('.name'),
      role: extractLabel('.role'),
    };
  });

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


def _esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def build_svg(data: dict, *, transparent: bool = True) -> str:
    """Build a pure, self-contained SVG string from EXTRACTOR_JS geometry data."""
    w, h = data["width"], data["height"]
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
    ]

    if data["fontFaces"]:
        out.append("  <style>")
        for ff in data["fontFaces"]:
            out.append(f"    {ff}")
        out.append("  </style>")

    out.append("  <defs>")
    if not transparent and data["hasGrid"]:
        out.append(
            f'    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">\n'
            f'      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="{_esc(data["gridColor"])}" stroke-width="1"/>\n'
            f'    </pattern>'
        )

    marker_map: dict[tuple[str, str], str] = {}

    def get_marker_id(marker_attr: str | None, stroke_color: str) -> str:
        if not marker_attr:
            return ""
        m = re.search(r"#([A-Za-z0-9_-]+)", marker_attr)
        if not m:
            return ""
        kind = m.group(1)
        key = (kind, stroke_color)
        if key not in marker_map:
            idx = len(marker_map)
            mid = f"{kind}-{idx}"
            marker_map[key] = mid
            if kind == "ar":
                out.append(
                    f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" '
                    f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
                    f'      <path d="M0 0 L10 5 L0 10 z" fill="{_esc(stroke_color)}"/>\n'
                    f'    </marker>'
                )
            else:
                out.append(
                    f'    <marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" '
                    f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
                    f'      <path d="M1 1 L9 5 L1 9" fill="none" stroke="{_esc(stroke_color)}" stroke-width="1.5"/>\n'
                    f'    </marker>'
                )
        return marker_map[key]

    for p in data["paths"]:
        p["_mid"] = get_marker_id(p["markerEnd"], p["stroke"])

    out.append("  </defs>")

    # 1. Background (omitted when exporting transparent SVG)
    if not transparent:
        out.append(f'  <rect width="{w}" height="{h}" fill="{_esc(data["bgColor"])}"/>')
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
            f'fill="{_esc(fill)}" stroke="{_esc(stroke)}"{sw}{da}/>'
        )
        lbl = g.get("label")
        if lbl:
            for im in lbl["imgs"]:
                if im.get("plateBg"):
                    out.append(
                        f'    <rect x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                        f'rx="{im.get("plateRadius", 3)}" fill="{_esc(im["plateBg"])}"/>'
                    )
                out.append(
                    f'    <image x="{im["innerX"]}" y="{im["innerY"]}" width="{im["innerW"]}" height="{im["innerH"]}" '
                    f'href="{_esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
            if lbl["dot"]:
                d = lbl["dot"]
                out.append(f'    <circle cx="{d["cx"]}" cy="{d["cy"]}" r="{d["r"]}" fill="{_esc(d["fill"])}"/>')
            if lbl["txt"]:
                t = lbl["txt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{_esc(t["color"])}" '
                    f'font-family="{_esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{_esc(t["weight"])}" letter-spacing="{_esc(t["letterSpacing"])}">'
                    f'{_esc(t["text"])}</text>'
                )
    out.append("  </g>")

    # 3. Rate limiter cards (.rl-card)
    if data["rlCards"]:
        out.append('  <g id="rate-limiter-cards">')
        for c in data["rlCards"]:
            b = c["box"]
            out.append(
                f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="{c["radius"]}" '
                f'fill="{_esc(c["fill"])}" stroke="{_esc(c["stroke"])}" stroke-width="{c["strokeW"]}"/>'
            )
            if c["topDot"]:
                d = c["topDot"]
                out.append(f'    <circle cx="{d["cx"]}" cy="{d["cy"]}" r="{d["r"]}" fill="{_esc(d["fill"])}"/>')
            if c["topTxt"]:
                t = c["topTxt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{_esc(t["color"])}" '
                    f'font-family="{_esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{_esc(t["weight"])}" letter-spacing="{_esc(t["letterSpacing"])}">'
                    f'{_esc(t["text"])}</text>'
                )
            if c["valImg"]:
                im = c["valImg"]
                out.append(
                    f'    <image x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                    f'href="{_esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
            if c["valTxt"]:
                t = c["valTxt"]
                out.append(
                    f'    <text x="{t["x"]}" y="{t["y"]}" fill="{_esc(t["color"])}" '
                    f'font-family="{_esc(t["family"])}" font-size="{t["size"]}" '
                    f'font-weight="{_esc(t["weight"])}" letter-spacing="{_esc(t["letterSpacing"])}">'
                    f'{_esc(t["text"])}</text>'
                )
        out.append("  </g>")

    # 4. Edges
    out.append('  <g id="edges">')
    for p in data["paths"]:
        da = f' stroke-dasharray="{_esc(p["dasharray"])}"' if p["dasharray"] else ""
        mk = f' marker-end="url(#{p["_mid"]})"' if p["_mid"] else ""
        out.append(
            f'    <path d="{_esc(p["d"])}" fill="none" stroke="{_esc(p["stroke"])}" '
            f'stroke-width="{p["strokeWidth"]}"{da}{mk}/>'
        )
    for t in data["edgeTexts"]:
        halo_attrs = (
            ""
            if transparent
            else f' stroke="{_esc(t["halo"])}" stroke-width="{t["haloWidth"]}" stroke-linejoin="round" paint-order="stroke"'
        )
        out.append(
            f'    <text x="{t["x"]}" y="{t["y"]}" text-anchor="{_esc(t["anchor"])}" '
            f'fill="{_esc(t["fill"])}"{halo_attrs} '
            f'font-family="{_esc(t["family"])}" font-size="{t["size"]}" '
            f'font-weight="{_esc(t["weight"])}" letter-spacing="{_esc(t["letterSpacing"])}">'
            f'{_esc(t["text"])}</text>'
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
                    f'fill="{_esc(tile["fill"])}" stroke="{_esc(tile["stroke"])}" stroke-width="{tile["strokeW"]}"/>'
                )
            for im in tile["imgs"]:
                out.append(
                    f'    <image x="{im["x"]}" y="{im["y"]}" width="{im["w"]}" height="{im["h"]}" '
                    f'href="{_esc(im["src"])}" preserveAspectRatio="xMidYMid meet"/>'
                )
        for lbl in (n["name"], n["role"]):
            if not lbl:
                continue
            sb = lbl["sBox"]
            if lbl["veil"] and lbl["veil"] != "none":
                out.append(
                    f'    <rect x="{sb["x"]}" y="{sb["y"]}" width="{sb["w"]}" height="{sb["h"]}" rx="3" '
                    f'fill="{_esc(lbl["veil"])}"/>'
                )
            for line in lbl["lines"]:
                out.append(
                    f'    <text x="{lbl["cx"]}" y="{line["y"]}" text-anchor="middle" '
                    f'fill="{_esc(lbl["color"])}" font-family="{_esc(lbl["family"])}" '
                    f'font-size="{lbl["size"]}" font-weight="{_esc(lbl["weight"])}" '
                    f'letter-spacing="{_esc(lbl["letterSpacing"])}">{_esc(line["text"])}</text>'
                )
    out.append("  </g>")

    # 6. Legend
    leg = data["legend"]
    if leg:
        b = leg["box"]
        out.append('  <g id="legend">')
        out.append(
            f'    <rect x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" rx="{leg["radius"]}" '
            f'fill="{_esc(leg["fill"])}" stroke="{_esc(leg["stroke"])}" stroke-width="{leg["strokeW"]}"/>'
        )
        for it in leg["items"]:
            k = it["kind"]
            if k == "line":
                da = ' stroke-dasharray="6 4"' if it["dashed"] else ""
                out.append(
                    f'    <line x1="{it["x1"]}" y1="{it["y"]}" x2="{it["x2"]}" y2="{it["y"]}" '
                    f'stroke="{_esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"{da}/>'
                )
            elif k == "rect":
                out.append(
                    f'    <rect x="{it["x"]}" y="{it["y"]}" width="{it["w"]}" height="{it["h"]}" rx="{it["radius"]}" '
                    f'fill="{_esc(it["fill"])}" stroke="{_esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"/>'
                )
            elif k == "badge":
                out.append(
                    f'    <rect x="{it["x"]}" y="{it["y"]}" width="{it["w"]}" height="{it["h"]}" rx="{it["radius"]}" '
                    f'fill="{_esc(it["fill"])}" stroke="{_esc(it["stroke"])}" stroke-width="{it["strokeWidth"]}"/>'
                )
                out.append(
                    f'    <text x="{it["cx"]}" y="{it["ty"]}" text-anchor="middle" '
                    f'fill="{_esc(it["color"])}" font-family="{_esc(it["family"])}" '
                    f'font-size="{it["size"]}" font-weight="{_esc(it["weight"])}">{_esc(it["text"])}</text>'
                )
            elif k == "text":
                out.append(
                    f'    <text x="{it["x"]}" y="{it["y"]}" fill="{_esc(it["color"])}" '
                    f'font-family="{_esc(it["family"])}" font-size="{it["size"]}" '
                    f'font-weight="{_esc(it["weight"])}" letter-spacing="{_esc(it["letterSpacing"])}">'
                    f'{_esc(it["text"])}</text>'
                )
        out.append("  </g>")

    out.append("</svg>\n")
    return "\n".join(out)


def find_chromium_executable() -> str | None:
    """Locate an existing Playwright Chromium binary if the pinned revision is absent."""
    roots = []
    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_path:
        roots.append(Path(env_path))
    roots.append(Path.home() / "Library" / "Caches" / "ms-playwright")
    roots.append(Path.home() / ".cache" / "ms-playwright")

    candidates: list[tuple[int, Path]] = []
    for root in roots:
        if not root.is_dir():
            continue
        for entry in root.iterdir():
            m = re.match(r"^(?:chromium_headless_shell|chromium)-(\d+)$", entry.name)
            if not m:
                continue
            rev = int(m.group(1))
            for pattern in (
                "chrome-headless-shell-mac-arm64/chrome-headless-shell",
                "chrome-headless-shell-mac-x64/chrome-headless-shell",
                "chrome-headless-shell-linux/chrome-headless-shell",
                "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                "chrome-mac/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                "chrome-linux/chrome",
            ):
                exe = entry / pattern
                if exe.is_file():
                    candidates.append((rev, exe))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return str(candidates[0][1])


def _launch_chromium(p):
    args = ["--no-sandbox", "--font-render-hinting=none"]
    try:
        return p.chromium.launch(args=args)
    except Exception:
        exe = find_chromium_executable()
        if exe:
            return p.chromium.launch(executable_path=exe, args=args)
        raise


def render_all_visuals(html_path: Path, out_dir: Path, scale: float = 2.0) -> dict:
    """Render light/dark PNGs and light/dark SVGs from a built HTML file in one browser session."""
    src = html_path.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    png_light = out_dir / "diagram.png"
    png_dark = out_dir / "diagram-dark.png"
    svg_light = out_dir / "diagram.svg"
    svg_dark = out_dir / "diagram-dark.svg"

    with sync_playwright() as p:
        browser = _launch_chromium(p)
        try:
            page = browser.new_page(
                viewport={"width": 1400, "height": 1000},
                device_scale_factor=scale,
            )
            page.goto(src.as_uri())
            dims = page.evaluate(
                "() => { const c = document.querySelector('.canvas'); return c ? {w: c.offsetWidth, h: c.offsetHeight} : {w: 1200, h: 800}; }"
            )
            vp_w = max(1200, int(dims["w"]) + 120)
            vp_h = max(900, int(dims["h"]) + 160)
            page.set_viewport_size({"width": vp_w, "height": vp_h})
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            page.wait_for_timeout(450)
            page.add_style_tag(content=SQUARE_CORNERS)

            # Light theme PNG + SVG (transparent background)
            page.evaluate("document.documentElement.removeAttribute('data-theme')")
            page.wait_for_timeout(120)
            canvas_el = page.query_selector(".canvas")
            if not canvas_el:
                raise RuntimeError(f"Missing .canvas element in {src.name}")
            canvas_el.screenshot(path=str(png_light), omit_background=True)
            light_data = page.evaluate(EXTRACTOR_JS)
            svg_light.write_text(build_svg(light_data, transparent=True), encoding="utf-8")

            # Dark theme PNG + SVG (transparent background)
            page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
            page.wait_for_timeout(120)
            canvas_el.screenshot(path=str(png_dark), omit_background=True)
            dark_data = page.evaluate(EXTRACTOR_JS)
            svg_dark.write_text(build_svg(dark_data, transparent=True), encoding="utf-8")
        finally:
            browser.close()

    return {
        "width": light_data["width"],
        "height": light_data["height"],
        "png_light_bytes": png_light.stat().st_size,
        "png_dark_bytes": png_dark.stat().st_size,
        "svg_light_bytes": svg_light.stat().st_size,
        "svg_dark_bytes": svg_dark.stat().st_size,
    }
