"""Deterministic coordinate layout & HTML draft generator following stack-diagram geometry rules."""
from __future__ import annotations

import html
from dataclasses import dataclass

from app.icons import format_icon_credits
from app.models import DiagramSpec, EdgeSpec, GroupSpec, NodeSpec

NODE_W = 132
NODE_H = 100
TILE_SIZE = 60
COL_STEP = 228
ROW_STEP = 204
MARGIN_X = 96
MARGIN_Y = 88


@dataclass
class PlacedNode:
    spec: NodeSpec
    cx: float
    top_y: float

    @property
    def left(self) -> float:
        return self.cx - NODE_W / 2

    @property
    def right(self) -> float:
        return self.cx + NODE_W / 2

    @property
    def bottom(self) -> float:
        return self.top_y + NODE_H


@dataclass
class PlacedGroup:
    spec: GroupSpec
    x: float
    y: float
    w: float
    h: float


def _deduplicate_grid(nodes: list[NodeSpec]) -> dict[str, tuple[int, int]]:
    used: set[tuple[int, int]] = set()
    coords: dict[str, tuple[int, int]] = {}
    for n in nodes:
        r = max(0, int(n.row))
        c = max(0, int(n.col))
        while (r, c) in used:
            c += 1
        used.add((r, c))
        coords[n.id] = (r, c)
    return coords


def _collect_descendant_nodes(
    gid: str,
    children_map: dict[str | None, list[str]],
    direct_nodes: dict[str | None, list[str]],
    visited: set[str] | None = None,
) -> list[str]:
    if visited is None:
        visited = set()
    if gid in visited:
        return []
    visited.add(gid)
    out = list(direct_nodes.get(gid, []))
    for child in children_map.get(gid, []):
        out.extend(_collect_descendant_nodes(child, children_map, direct_nodes, visited))
    return out


def _compute_group_boxes(
    groups_by_id: dict[str, GroupSpec],
    children_map: dict[str | None, list[str]],
    direct_nodes: dict[str | None, list[str]],
    placed_nodes: dict[str, PlacedNode],
) -> dict[str, PlacedGroup]:
    boxes: dict[str, PlacedGroup] = {}

    def compute(gid: str, visiting: set[str]) -> PlacedGroup | None:
        if gid in boxes:
            return boxes[gid]
        if gid in visiting:
            return None
        visiting.add(gid)

        grp = groups_by_id[gid]
        min_x = float("inf")
        min_y = float("inf")
        max_x = float("-inf")
        max_y = float("-inf")

        for nid in direct_nodes.get(gid, []):
            pn = placed_nodes[nid]
            min_x = min(min_x, pn.cx - 90)
            max_x = max(max_x, pn.cx + 90)
            min_y = min(min_y, pn.top_y - 48)
            max_y = max(max_y, pn.top_y + 128)

        for cid in children_map.get(gid, []):
            cbox = compute(cid, visiting)
            if cbox:
                min_x = min(min_x, cbox.x - 28)
                max_x = max(max_x, cbox.x + cbox.w + 28)
                min_y = min(min_y, cbox.y - 52)
                max_y = max(max_y, cbox.y + cbox.h + 28)

        visiting.remove(gid)

        if min_x == float("inf"):
            return None

        pg = PlacedGroup(
            spec=grp,
            x=min_x,
            y=min_y,
            w=max_x - min_x,
            h=max_y - min_y,
        )
        boxes[gid] = pg
        return pg

    for gid in groups_by_id:
        compute(gid, set())

    return boxes


def _shift_subtree(
    gid: str,
    dx: float,
    dy: float,
    children_map: dict[str | None, list[str]],
    direct_nodes: dict[str | None, list[str]],
    placed_nodes: dict[str, PlacedNode],
) -> None:
    for nid in _collect_descendant_nodes(gid, children_map, direct_nodes):
        placed_nodes[nid].cx += dx
        placed_nodes[nid].top_y += dy


def _rect_intersects(ax: float, ay: float, aw: float, ah: float, bx: float, by: float, bw: float, bh: float) -> bool:
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def compute_layout(spec: DiagramSpec) -> tuple[dict[str, PlacedNode], list[PlacedGroup], int, int]:
    """Compute non-overlapping positions for all nodes and groups, plus canvas dimensions."""
    grid_coords = _deduplicate_grid(spec.nodes)
    placed_nodes: dict[str, PlacedNode] = {}
    for n in spec.nodes:
        r, c = grid_coords[n.id]
        cx = MARGIN_X + c * COL_STEP
        top_y = MARGIN_Y + r * ROW_STEP
        placed_nodes[n.id] = PlacedNode(spec=n, cx=float(cx), top_y=float(top_y))

    groups_by_id: dict[str, GroupSpec] = {g.id: g for g in spec.groups}
    children_map: dict[str | None, list[str]] = {}
    direct_nodes: dict[str | None, list[str]] = {}

    for g in spec.groups:
        pid = g.parent_id if (g.parent_id in groups_by_id and g.parent_id != g.id) else None
        children_map.setdefault(pid, []).append(g.id)

    for n in spec.nodes:
        gid = n.group_id if n.group_id in groups_by_id else None
        direct_nodes.setdefault(gid, []).append(n.id)

    # Resolve sibling group overlaps across passes
    for _ in range(8):
        boxes = _compute_group_boxes(groups_by_id, children_map, direct_nodes, placed_nodes)
        moved = False
        for pid, sibs in children_map.items():
            sib_boxes = [boxes[s] for s in sibs if s in boxes]
            sib_boxes.sort(key=lambda b: (b.x, b.y))
            for i in range(len(sib_boxes)):
                for j in range(i + 1, len(sib_boxes)):
                    a, b = sib_boxes[i], sib_boxes[j]
                    if _rect_intersects(a.x - 12, a.y - 12, a.w + 24, a.h + 24, b.x, b.y, b.w, b.h):
                        left_g, right_g = (a, b) if (a.x + a.w / 2) <= (b.x + b.w / 2) else (b, a)
                        dx = (left_g.x + left_g.w + 36) - right_g.x
                        top_g, bot_g = (a, b) if (a.y + a.h / 2) <= (b.y + b.h / 2) else (b, a)
                        dy = (top_g.y + top_g.h + 36) - bot_g.y
                        if dx > 0 and (dy <= 0 or dx <= dy * 1.4):
                            _shift_subtree(right_g.spec.id, dx, 0, children_map, direct_nodes, placed_nodes)
                        elif dy > 0:
                            _shift_subtree(bot_g.spec.id, 0, dy, children_map, direct_nodes, placed_nodes)
                        moved = True
                        break
                if moved:
                    break
            if moved:
                break
        if not moved:
            break

    boxes = _compute_group_boxes(groups_by_id, children_map, direct_nodes, placed_nodes)

    # Push ungrouped nodes out of any group box they accidentally sit inside
    for nid in direct_nodes.get(None, []):
        pn = placed_nodes[nid]
        for box in boxes.values():
            if _rect_intersects(pn.left - 8, pn.top_y - 8, NODE_W + 16, NODE_H + 16, box.x, box.y, box.w, box.h):
                shift_x = (box.x + box.w + 40) - pn.left
                pn.cx += shift_x

    boxes = _compute_group_boxes(groups_by_id, children_map, direct_nodes, placed_nodes)

    # Normalize global origin so everything sits comfortably inside canvas padding
    min_x = min(
        [pn.left for pn in placed_nodes.values()] + [b.x for b in boxes.values()],
        default=48.0,
    )
    min_y = min(
        [pn.top_y for pn in placed_nodes.values()] + [b.y for b in boxes.values()],
        default=48.0,
    )
    dx_norm = 48.0 - min_x
    dy_norm = 44.0 - min_y
    if abs(dx_norm) > 0.5 or abs(dy_norm) > 0.5:
        for pn in placed_nodes.values():
            pn.cx += dx_norm
            pn.top_y += dy_norm
        for b in boxes.values():
            b.x += dx_norm
            b.y += dy_norm

    max_x = max(
        [pn.right for pn in placed_nodes.values()] + [b.x + b.w for b in boxes.values()],
        default=900.0,
    )
    max_y = max(
        [pn.bottom for pn in placed_nodes.values()] + [b.y + b.h for b in boxes.values()],
        default=460.0,
    )

    extra_legend_h = 68 if spec.show_canvas_legend else 0
    canvas_w = max(840, int(round(max_x + 56)))
    canvas_h = max(440, int(round(max_y + 48 + extra_legend_h)))

    # Order groups parent-before-child so nested groups render on top
    ordered_groups: list[PlacedGroup] = []
    seen_groups: set[str] = set()

    def walk_groups(pid: str | None) -> None:
        for gid in children_map.get(pid, []):
            if gid in seen_groups:
                continue
            seen_groups.add(gid)
            if gid in boxes:
                ordered_groups.append(boxes[gid])
            walk_groups(gid)

    walk_groups(None)
    return placed_nodes, ordered_groups, canvas_w, canvas_h


def _segment_hits_box(x1: float, y1: float, x2: float, y2: float, box: tuple[float, float, float, float]) -> bool:
    bx1, by1, bx2, by2 = box
    sx1, sx2 = min(x1, x2), max(x1, x2)
    sy1, sy2 = min(y1, y2), max(y1, y2)
    return sx1 < bx2 and sx2 > bx1 and sy1 < by2 and sy2 > by1


def _segments_to_path(pts: list[tuple[float, float]]) -> str:
    parts = [f"M{pts[0][0]:.0f} {pts[0][1]:.0f}"]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if abs(x1 - x0) >= abs(y1 - y0):
            if abs(x1 - x0) > 0.5:
                parts.append(f"H{x1:.0f}")
        else:
            if abs(y1 - y0) > 0.5:
                parts.append(f"V{y1:.0f}")
    return " ".join(parts)


def _count_path_hits(
    pts: list[tuple[float, float]],
    obstacles: dict[str, tuple[float, float, float, float]],
) -> int:
    hits = 0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        for box in obstacles.values():
            if _segment_hits_box(x0, y0, x1, y1, box):
                hits += 1
    return hits


def _path_length(pts: list[tuple[float, float]]) -> float:
    return sum(abs(x1 - x0) + abs(y1 - y0) for (x0, y0), (x1, y1) in zip(pts, pts[1:]))


def _route_edge(
    edge: EdgeSpec,
    src: PlacedNode,
    dst: PlacedNode,
    all_nodes: dict[str, PlacedNode],
    edge_idx: int,
    pair_index: int,
    pair_total: int,
    src_fan_y: float = 0.0,
    dst_fan_y: float = 0.0,
) -> tuple[str, tuple[float, float] | None, str]:
    """Generate an orthogonal SVG path, label (x, y), and text-anchor avoiding node boxes."""
    obstacles = {
        nid: (pn.left - 6, pn.top_y - 6, pn.right + 6, pn.bottom + 6)
        for nid, pn in all_nodes.items()
        if nid not in (src.spec.id, dst.spec.id)
    }

    same_row = abs(src.top_y - dst.top_y) <= 20
    same_col = abs(src.cx - dst.cx) <= 20

    if same_row and src.spec.id != dst.spec.id:
        going_right = dst.cx > src.cx
        if pair_total <= 1:
            y = src.top_y + 30
            ly = y - 8
        elif pair_total == 2:
            if pair_index == 0:
                y = src.top_y + 20
                ly = y - 8
            else:
                y = src.top_y + 42
                ly = y + 14
        else:
            rel = pair_index - (pair_total - 1) / 2.0
            y = src.top_y + 30 + rel * 16
            ly = (y - 8) if (pair_index % 2 == 0) else (y + 14)

        x1 = (src.cx + 34) if going_right else (src.cx - 34)
        x2 = (dst.cx - 34) if going_right else (dst.cx + 34)
        blocked = any(_segment_hits_box(x1, y, x2, y, box) for box in obstacles.values())
        if not blocked:
            d = f"M{x1:.0f} {y:.0f} H{x2:.0f}"
            return d, ((x1 + x2) / 2, ly), "middle"

        # Detour cleanly above the row
        lane_y = src.top_y - 24 - (edge_idx % 4) * 14
        pair_off = (pair_index - (pair_total - 1) / 2.0) * 14 if pair_total > 1 else 0.0
        sx1 = src.cx + pair_off
        sy1 = src.top_y - 6
        sx2 = dst.cx + pair_off
        sy2 = dst.top_y - 6
        d = f"M{sx1:.0f} {sy1:.0f} V{lane_y:.0f} H{sx2:.0f} V{sy2:.0f}"
        return d, ((sx1 + sx2) / 2, lane_y - 7), "middle"

    if same_col and src.spec.id != dst.spec.id:
        going_down = dst.top_y > src.top_y
        if pair_total <= 1:
            x = src.cx
            lx = x + 10
            anchor = "start"
        elif pair_total == 2:
            if pair_index == 0:
                x = src.cx - 14
                lx = x - 8
                anchor = "end"
            else:
                x = src.cx + 14
                lx = x + 8
                anchor = "start"
        else:
            rel = pair_index - (pair_total - 1) / 2.0
            x = src.cx + rel * 14
            is_left = pair_index % 2 == 0
            lx = x - 8 if is_left else x + 8
            anchor = "end" if is_left else "start"

        y1 = (src.bottom + 4) if going_down else (src.top_y - 6)
        y2 = (dst.top_y - 6) if going_down else (dst.bottom + 4)
        blocked = any(_segment_hits_box(x, y1, x, y2, box) for box in obstacles.values())
        if not blocked:
            d = f"M{x:.0f} {y1:.0f} V{y2:.0f}"
            return d, (lx, (y1 + y2) / 2), anchor

        # Detour cleanly via side corridor
        lane_x = src.right + 22 + (edge_idx % 4) * 14
        sy1 = src.top_y + 30
        sy2 = dst.top_y + 30
        sx1 = src.cx + 34
        sx2 = dst.cx + 34
        d = f"M{sx1:.0f} {sy1:.0f} H{lane_x:.0f} V{sy2:.0f} H{sx2:.0f}"
        return d, (lane_x + 8, (sy1 + sy2) / 2), "start"

    # Different row and column: evaluate candidate orthogonal routes to avoid node boxes
    going_right = dst.cx >= src.cx
    going_down = dst.top_y > src.top_y
    pair_off = (pair_index - (pair_total - 1) / 2.0) * 14 if pair_total > 1 else 0.0

    sx_h = (src.cx + 34) if going_right else (src.cx - 34)
    dx_h = (dst.cx - 34) if going_right else (dst.cx + 34)
    sy_h = max(src.top_y + 12, min(src.top_y + 48, src.top_y + 30 + src_fan_y))
    dy_h = max(dst.top_y + 12, min(dst.top_y + 48, dst.top_y + 30 + dst_fan_y))

    sx_v = src.cx + pair_off
    dx_v = dst.cx + pair_off
    sy_v = (src.bottom + 4) if going_down else (src.top_y - 6)
    dy_v = (dst.top_y - 6) if going_down else (dst.bottom + 4)

    stagger_x = ((edge_idx % 5) - 2) * 8
    raw_mid_x = ((src.right + dst.left) / 2 if going_right else (dst.right + src.left) / 2) + stagger_x
    if going_right:
        mid_x = max(sx_h + 12, min(dx_h - 12, raw_mid_x))
    else:
        mid_x = min(sx_h - 12, max(dx_h + 12, raw_mid_x))

    stagger_y = ((edge_idx % 5) - 2) * 8
    raw_mid_y = (sy_v + dy_v) / 2 + stagger_y
    if going_down:
        mid_y = max(sy_v + 12, min(dy_v - 12, raw_mid_y))
    else:
        mid_y = min(sy_v - 12, max(dy_v + 12, raw_mid_y))

    # Candidate 1: H-V-H
    pts_hvh = [(sx_h, sy_h), (mid_x, sy_h), (mid_x, dy_h), (dx_h, dy_h)]
    if abs(mid_x - sx_h) >= abs(dx_h - mid_x):
        lbl_hvh = ((sx_h + mid_x) / 2, sy_h - 8)
    else:
        lbl_hvh = ((mid_x + dx_h) / 2, dy_h - 8)

    # Candidate 2: H-V
    pts_hv = [(sx_h, sy_h), (dx_v, sy_h), (dx_v, dy_v)]
    lbl_hv = ((sx_h + dx_v) / 2, sy_h - 8)

    # Candidate 3: V-H
    pts_vh = [(sx_v, sy_v), (sx_v, dy_h), (dx_h, dy_h)]
    lbl_vh = ((sx_v + dx_h) / 2, dy_h - 8)

    # Candidate 4: V-H-V
    pts_vhv = [(sx_v, sy_v), (sx_v, mid_y), (dx_v, mid_y), (dx_v, dy_v)]
    lbl_vhv = ((sx_v + dx_v) / 2, mid_y - 8)

    prefer_horiz = abs(dst.cx - src.cx) >= abs(dst.top_y - src.top_y)
    candidates = [
        ("hvh", pts_hvh, lbl_hvh, 0 if prefer_horiz else 2),
        ("hv", pts_hv, lbl_hv, 1),
        ("vh", pts_vh, lbl_vh, 1),
        ("vhv", pts_vhv, lbl_vhv, 2 if prefer_horiz else 0),
    ]

    best = min(
        candidates,
        key=lambda c: (_count_path_hits(c[1], obstacles), c[3], _path_length(c[1])),
    )
    _, best_pts, best_lbl, _ = best
    return _segments_to_path(best_pts), best_lbl, "middle"


def _edge_classes(edge: EdgeSpec) -> tuple[str, str, str]:
    """Return (path_class, text_class, marker_id)."""
    dash = " dash" if (edge.dashed or edge.kind == "dev") else ""
    if edge.kind == "aws":
        return f"aws{dash}", "el", "open"
    if edge.kind == "primary":
        return f"e{dash}", "el a", "ar"
    return f"n{dash}", "el", "ar"


def _group_label_icon_html(icon_key: str, manifest: dict, group_style: str) -> str:
    meta = manifest.get(icon_key) or {}
    has_dark = bool(meta.get("dark"))
    if has_dark:
        return (
            f'<img class="lt" src="%%ICON_{icon_key}%%" alt="">'
            f'<img class="dk" src="%%ICON_{icon_key}_dark%%" alt="">'
        )
    # Give generic / monochrome dark icons a subtle white plate in dark theme
    is_aws_style = group_style.startswith("aws")
    plate_cls = "" if is_aws_style else ' class="plate"'
    return f'<img{plate_cls} src="%%ICON_{icon_key}%%" alt="">'


def render_draft_html(spec: DiagramSpec, manifest: dict) -> str:
    """Render the self-contained template draft HTML with %%FONT_*%% and %%ICON_*%% tokens."""
    placed_nodes, ordered_groups, canvas_w, canvas_h = compute_layout(spec)

    # Build groups markup
    group_lines: list[str] = []
    for g in ordered_groups:
        cls = "group " + " ".join(part for part in g.spec.style.split() if part)
        icon_html = ""
        if g.spec.icon:
            icon_html = _group_label_icon_html(g.spec.icon, manifest, g.spec.style)
        group_lines.append(
            f'    <div class="{html.escape(cls, quote=True)}" '
            f'style="left:{g.x:.0f}px; top:{g.y:.0f}px; width:{g.w:.0f}px; height:{g.h:.0f}px;">\n'
            f'      <div class="g-label">{icon_html}{html.escape(g.spec.label)}</div>\n'
            f'    </div>'
        )

    # Build edges markup
    pair_totals: dict[tuple[str, str], int] = {}
    side_slots: dict[tuple[str, str], list[tuple[float, int]]] = {}
    for idx, edge in enumerate(spec.edges):
        src = placed_nodes.get(edge.source)
        dst = placed_nodes.get(edge.target)
        if not src or not dst:
            continue
        pair_key = tuple(sorted((edge.source, edge.target)))
        pair_totals[pair_key] = pair_totals.get(pair_key, 0) + 1
        same_row = abs(src.top_y - dst.top_y) <= 20
        same_col = abs(src.cx - dst.cx) <= 20
        if not same_row and not same_col:
            going_right = dst.cx >= src.cx
            src_side = "right" if going_right else "left"
            dst_side = "left" if going_right else "right"
            side_slots.setdefault((edge.source, src_side), []).append((dst.top_y, idx))
            side_slots.setdefault((edge.target, dst_side), []).append((src.top_y, idx))

    src_fan_map: dict[int, float] = {}
    dst_fan_map: dict[int, float] = {}
    for idx, edge in enumerate(spec.edges):
        src = placed_nodes.get(edge.source)
        dst = placed_nodes.get(edge.target)
        if not src or not dst:
            continue
        same_row = abs(src.top_y - dst.top_y) <= 20
        same_col = abs(src.cx - dst.cx) <= 20
        if same_row or same_col:
            continue
        going_right = dst.cx >= src.cx
        s_entries = sorted(side_slots.get((edge.source, "right" if going_right else "left"), []))
        if len(s_entries) > 1:
            mid = (len(s_entries) - 1) / 2.0
            step = min(14.0, 32.0 / max(1, len(s_entries) - 1))
            for pos, (_, e_idx) in enumerate(s_entries):
                if e_idx == idx:
                    src_fan_map[idx] = (pos - mid) * step
        d_entries = sorted(side_slots.get((edge.target, "left" if going_right else "right"), []))
        if len(d_entries) > 1:
            mid = (len(d_entries) - 1) / 2.0
            step = min(14.0, 32.0 / max(1, len(d_entries) - 1))
            for pos, (_, e_idx) in enumerate(d_entries):
                if e_idx == idx:
                    dst_fan_map[idx] = (pos - mid) * step

    placed_label_boxes: list[tuple[float, float, float, float]] = [
        (pn.left - 2, pn.top_y - 2, pn.right + 2, pn.bottom + 2)
        for pn in placed_nodes.values()
    ]

    def _label_bbox(x: float, y: float, text: str, anchor: str) -> tuple[float, float, float, float]:
        w = max(24.0, len(text) * 6.4)
        h = 13.0
        if anchor == "start":
            return (x, y - h + 2, x + w, y + 2)
        if anchor == "end":
            return (x - w, y - h + 2, x, y + 2)
        return (x - w / 2, y - h + 2, x + w / 2, y + 2)

    edge_path_lines: list[str] = []
    edge_text_lines: list[str] = []
    pair_counts: dict[tuple[str, str], int] = {}
    for idx, edge in enumerate(spec.edges):
        src = placed_nodes.get(edge.source)
        dst = placed_nodes.get(edge.target)
        if not src or not dst:
            continue
        pair_key = tuple(sorted((edge.source, edge.target)))
        occ = pair_counts.get(pair_key, 0)
        pair_counts[pair_key] = occ + 1
        pair_total = pair_totals[pair_key]

        d, label_pos, anchor = _route_edge(
            edge,
            src,
            dst,
            placed_nodes,
            idx,
            occ,
            pair_total,
            src_fan_y=src_fan_map.get(idx, 0.0),
            dst_fan_y=dst_fan_map.get(idx, 0.0),
        )
        p_cls, t_cls, marker = _edge_classes(edge)
        edge_path_lines.append(
            f'      <path class="{p_cls}" d="{d}" marker-end="url(#{marker})"/>'
        )
        lbl_text = edge.label.strip()
        if lbl_text and label_pos:
            lx, ly = label_pos
            candidate_offsets = [0.0, 16.0, -16.0, 28.0, -28.0, 40.0, -40.0]
            chosen_ly = ly
            chosen_box = _label_bbox(lx, ly, lbl_text, anchor)
            for dy in candidate_offsets:
                box = _label_bbox(lx, ly + dy, lbl_text, anchor)
                if not any(
                    box[0] < pb[2] and box[2] > pb[0] and box[1] < pb[3] and box[3] > pb[1]
                    for pb in placed_label_boxes
                ):
                    chosen_ly = ly + dy
                    chosen_box = box
                    break
            placed_label_boxes.append(chosen_box)
            edge_text_lines.append(
                f'      <text class="{t_cls}" x="{lx:.0f}" y="{chosen_ly:.0f}" text-anchor="{anchor}">'
                f'{html.escape(lbl_text)}</text>'
            )
    edge_lines = edge_path_lines + edge_text_lines

    # Build nodes markup
    node_lines: list[str] = []
    for n in spec.nodes:
        pn = placed_nodes[n.id]
        tile_style = (n.tile_style or "default").strip()
        meta = manifest.get(n.icon) or {}
        if tile_style == "default" and meta.get("white_fill"):
            tile_cls = "tile dark"
        elif tile_style == "default":
            tile_cls = "tile"
        else:
            tile_cls = f"tile {tile_style}"

        role_html = (
            f'<div class="role"><span>{html.escape(n.role)}</span></div>'
            if n.role.strip()
            else ""
        )
        # Widen slightly if long name (e.g. AWS/GCP/Azure full names)
        width_style = ""
        left_px = pn.left
        if len(n.name) >= 18:
            left_px = pn.cx - 76
            width_style = " width:152px;"

        node_lines.append(
            f'    <div class="node" style="left:{left_px:.0f}px;top:{pn.top_y:.0f}px;{width_style}">\n'
            f'      <div class="{html.escape(tile_cls, quote=True)}"><img src="%%ICON_{n.icon}%%" alt=""></div>\n'
            f'      <div class="name"><span>{html.escape(n.name)}</span></div>{role_html}\n'
            f'    </div>'
        )

    # Optional in-canvas legend
    legend_canvas_html = ""
    if spec.show_canvas_legend:
        legend_top = canvas_h - 58
        legend_canvas_html = (
            f'    <div class="canvas-legend" style="left:24px; top:{legend_top}px;">\n'
            f'      <div class="cl-title">Legend</div>\n'
            f'      <div class="cl-grid">\n'
            f'        <div class="cl-item"><span class="sw"></span>primary flow</div>\n'
            f'        <div class="cl-item"><span class="sw n"></span>internal</div>\n'
            f'        <div class="cl-item"><span class="sw n dash"></span>dev / async</div>\n'
            f'      </div>\n'
            f'    </div>'
        )

    lede_html = (
        f'<p class="lede">{html.escape(spec.lede)}</p>' if spec.lede.strip() else ""
    )
    credits = format_icon_credits(manifest)
    lang = html.escape(spec.lang or "en", quote=True)
    title = html.escape(spec.title)
    kicker = html.escape(spec.kicker or "architecture / horus")

    groups_block = "\n".join(group_lines)
    edges_block = "\n".join(edge_lines)
    nodes_block = "\n".join(node_lines)

    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<style>
:root {{
  color-scheme: light;
  --color-paper:   oklch(98.5% 0.004 250);
  --color-paper-2: oklch(96.5% 0.005 252);
  --color-rule:    oklch(93% 0.007 255);
  --color-rule-2:  oklch(83% 0.011 255);
  --color-muted:   oklch(56% 0.013 255);
  --color-neutral: oklch(46% 0.015 255);
  --color-ink-2:   oklch(34% 0.018 257);
  --color-ink:     oklch(24% 0.020 258);
  --color-accent:  oklch(58% 0.20 256);
  --color-graphite:oklch(24% 0.018 260);
  --color-g1:      oklch(68% 0.15 55);
  --color-g1-soft: oklch(78% 0.12 55);
  --color-g1-ink:  oklch(52% 0.14 50);
  --color-g1-tint: oklch(96.5% 0.015 60 / .5);
  --color-accent-soft: oklch(58% 0.20 256 / .45);
  --color-accent-tint: oklch(97% 0.012 256 / .5);
  --font-display: "Geist", "Hiragino Sans", "Yu Gothic UI", "Noto Sans CJK JP", "Noto Sans JP", ui-sans-serif, system-ui, sans-serif;
  --font-body: "Hiragino Sans", "Yu Gothic UI", "Noto Sans CJK JP", "Noto Sans JP", ui-sans-serif, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, monospace;
  --space-xs: 4px; --space-sm: 8px; --space-md: 16px; --space-lg: 24px; --space-xl: 40px; --space-2xl: 64px;
  --radius-card: 10px; --radius-tile: 12px;
  --color-veil: oklch(98.5% 0.004 250 / .82);
}}
[data-theme="dark"] {{
  color-scheme: dark;
  --color-paper:   oklch(18% 0.012 255);
  --color-paper-2: oklch(22% 0.014 255);
  --color-rule:    oklch(24% 0.013 255);
  --color-rule-2:  oklch(38% 0.018 255);
  --color-muted:   oklch(65% 0.014 255);
  --color-neutral: oklch(72% 0.012 255);
  --color-ink-2:   oklch(85% 0.010 255);
  --color-ink:     oklch(94% 0.008 255);
  --color-accent:  oklch(70% 0.16 256);
  --color-graphite:oklch(31% 0.020 260);
  --color-g1:      oklch(70% 0.14 55);
  --color-g1-soft: oklch(58% 0.11 55);
  --color-g1-ink:  oklch(78% 0.12 55);
  --color-g1-tint: oklch(26% 0.030 60 / .40);
  --color-accent-soft: oklch(70% 0.16 256 / .5);
  --color-accent-tint: oklch(28% 0.045 256 / .35);
  --color-veil: oklch(18% 0.012 255 / .82);
}}
@font-face {{ font-family:"Geist"; font-style:normal; font-weight:100 900; font-display:swap;
  src:url(data:font/woff2;base64,%%FONT_DISPLAY%%) format("woff2"); }}
@font-face {{ font-family:"JetBrains Mono"; font-style:normal; font-weight:100 800; font-display:swap;
  src:url(data:font/woff2;base64,%%FONT_JBM%%) format("woff2"); }}
.kicker, .node .role, .el, .legend, .canvas-legend, .foot {{ letter-spacing: 0.04em; }}
* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ overflow-x: clip; }}
body {{ background: var(--color-paper); color: var(--color-ink); font-family: var(--font-body); padding: var(--space-xl) var(--space-lg) var(--space-2xl); }}
.page {{ width: fit-content; max-width: 100%; margin: 0 auto; }}

.head {{ display:grid; grid-template-columns: 1fr auto; gap: var(--space-lg); align-items:end;
  padding-bottom: var(--space-md); border-bottom: 1px solid var(--color-rule-2); margin-bottom: var(--space-lg); }}
.kicker {{ font-family: var(--font-mono); font-size: 11px;
  color: var(--color-accent); margin-bottom: var(--space-sm); }}
h1 {{ font-family: var(--font-display); font-weight: 700; font-size: clamp(22px, 4vw, 30px);
  letter-spacing: -0.005em; line-height: 1.2; }}
.lede {{ max-width: 340px; font-size: 12px; line-height: 1.7; color: var(--color-neutral); padding-bottom: 2px; }}
@media (max-width: 680px) {{ .head {{ grid-template-columns: 1fr; align-items:start; }} .lede {{ max-width:none; }} }}

.scroller {{ overflow-x: auto; border: 1px solid var(--color-rule-2); border-radius: var(--radius-card); }}
.canvas {{ position: relative; width: {canvas_w}px; height: {canvas_h}px; background: var(--color-paper);
  background-image:
    linear-gradient(var(--color-rule) 1px, transparent 1px),
    linear-gradient(90deg, var(--color-rule) 1px, transparent 1px);
  background-size: 24px 24px; background-position: -1px -1px; }}

.group {{ position:absolute; border-radius: var(--radius-tile); }}
.g-label {{ position:absolute; top:12px; left:12px; display:flex; align-items:center; gap:6px;
  font-family: var(--font-display); font-size: 12px; font-weight: 600;
  color: var(--color-neutral); white-space: nowrap; }}
.g-label img {{ width: 14px; height: 14px; object-fit:contain; }}
.g-label img.dk, .tile img.dk {{ display:none; }}
[data-theme="dark"] .g-label img.lt, [data-theme="dark"] .tile img.lt {{ display:none; }}
[data-theme="dark"] .g-label img.dk, [data-theme="dark"] .tile img.dk {{ display:block; }}
[data-theme="dark"] .g-label img.plate {{ background:#fff; border-radius:3px; padding:2px; width:18px; height:18px; }}
.group.ga {{ border:1.5px solid var(--color-g1); background: var(--color-g1-tint); }}
.group.ga-nested {{ border:1.5px dashed var(--color-g1-soft); background: var(--color-g1-tint); }}
.group.gb {{ border:1.5px solid var(--color-accent-soft); background: var(--color-accent-tint); }}
.group.ga > .g-label, .group.ga-nested > .g-label {{ color: var(--color-g1-ink); }}
.group.gb > .g-label {{ color: var(--color-accent); }}
.group.aws {{ border:1.5px solid var(--color-ink); border-radius:0; }}
.group.aws > .g-label {{ top:-1.5px; left:-1.5px; gap:8px; color: var(--color-ink); }}
.group.aws > .g-label img {{ width:30px; height:30px; }}
.group.aws.az > .g-label {{ top:8px; left:12px; }}
.group.aws.region, .group.aws.az {{ border-color:#00A4A6; border-style:dashed; }}
.group.aws.vpc {{ border-color:#8C4FFF; }}
.group.aws.private {{ border-color:#00A4A6; }}
.group.aws.public {{ border-color:#7AA116; }}
.group.gcp {{ border:1.5px solid #4285F4; border-radius:6px; }}
.group.azure {{ border:1.5px solid #0078D4; border-radius:6px; }}
.group.gcp > .g-label, .group.azure > .g-label {{ gap:8px; color: var(--color-ink); }}
.group.gcp > .g-label img, .group.azure > .g-label img {{ width:20px; height:20px; }}
.group.gcp.region, .group.azure.region {{ border-color: var(--color-rule-2); background: var(--color-paper-2); }}
.group.gcp.vpc {{ border:1.5px dashed var(--color-ink-2); }}
.group.gcp.subnet {{ border:1px dashed var(--color-neutral); }}
.group.gcp.zone {{ border-color:#34A853; }}
.group.azure.rg {{ border:1.5px dashed #0096D7; }}
.group.azure.vnet {{ border:1.5px solid #A4CBFB; }}
.group.azure.subnet {{ border:1px solid #A4CBFB; }}
.group.azure.zone {{ border-color:#FFD965; }}

.node {{ position:absolute; width:132px; text-align:center; }}
.tile {{ width:60px; height:60px; margin:0 auto; border-radius: var(--radius-tile);
  background:#fff; border:1px solid var(--color-rule-2); display:grid; place-items:center;
  box-shadow: 0 1px 2px oklch(24% 0.02 258 / 0.05); transition: border-color .15s cubic-bezier(0.16,1,0.3,1); }}
.node:hover .tile {{ border-color: var(--color-accent); }}
.tile img {{ width:34px; height:34px; object-fit:contain; }}
.tile.wide img {{ width:44px; }}
.tile.dark {{ background: var(--color-graphite); border-color: var(--color-graphite); }}
.tile.bare {{ background:none; border:none; box-shadow:none; }}
.tile.bare img {{ width:60px; height:60px; }}
.tile.bare.res img {{ width:44px; height:44px; }}
.node .name {{ font-family: var(--font-display); font-weight:600; font-size:13px; margin-top: var(--space-sm); letter-spacing:0; line-height:1.25; }}
.node .role {{ font-family: var(--font-mono); font-size:9.5px; color: var(--color-muted); margin-top:2px; line-height:1.3; }}
.node .name span, .node .role span {{ background: var(--color-veil); backdrop-filter: blur(1.5px);
  padding: 0 var(--space-xs); border-radius: 3px; -webkit-box-decoration-break: clone; box-decoration-break: clone; }}

svg.edges {{ position:absolute; inset:0; width:{canvas_w}px; height:{canvas_h}px; pointer-events:none; }}
.e  {{ stroke: var(--color-accent); stroke-width:1.7; fill:none; }}
.n  {{ stroke: var(--color-neutral); stroke-width:1.4; fill:none; }}
path.aws {{ stroke: var(--color-ink); stroke-width:1.6; fill:none; }}
.dash {{ stroke-dasharray:4 5; }}
.el {{ font-family: var(--font-mono); font-size:10.5px; fill: var(--color-neutral);
  paint-order: stroke; stroke: var(--color-paper); stroke-width:4px; stroke-linejoin:round; }}
.el.a {{ fill: var(--color-accent); font-weight: 500; }}

.canvas-legend {{ position:absolute; padding:8px 14px;
  border-radius: var(--radius-tile); border:1px solid var(--color-rule-2);
  background: var(--color-veil); backdrop-filter: blur(2px); }}
.canvas-legend .cl-title {{ font-family: var(--font-mono); font-size:9.5px; font-weight:600;
  text-transform:uppercase; letter-spacing:0.08em; color: var(--color-muted); margin-bottom:4px; }}
.canvas-legend .cl-grid {{ display:flex; gap:18px; align-items:center;
  font-family: var(--font-mono); font-size:10px; color: var(--color-ink-2); }}
.canvas-legend .cl-item {{ display:flex; align-items:center; gap:8px; white-space:nowrap; }}
.canvas-legend .sw {{ display:inline-block; width:26px; border-top:2px solid var(--color-accent); }}
.canvas-legend .sw.n {{ border-color: var(--color-neutral); border-top-width:1.5px; }}
.canvas-legend .sw.dash {{ border-top-style: dashed; }}

.legend {{ display:flex; gap: var(--space-lg); align-items:center; margin-top: var(--space-md);
  font-family: var(--font-mono); font-size:10px; color: var(--color-muted); flex-wrap:wrap; }}
.legend .sw {{ display:inline-block; width:30px; vertical-align:middle; margin-right:6px;
  border-top:1.6px solid var(--color-accent); }}
.legend .sw.n {{ border-color: var(--color-neutral); border-top-width:1.4px; }}
.legend .sw.dash {{ border-top-style: dashed; }}

.foot {{ margin-top: var(--space-xl); padding-top: var(--space-md); border-top: 1px solid var(--color-rule-2);
  display:flex; justify-content:space-between; gap: var(--space-md); flex-wrap:wrap;
  font-family: var(--font-mono); font-size:10px; color: var(--color-muted); }}
.foot a {{ color: inherit; text-decoration-color: var(--color-rule-2); text-underline-offset: 2px; }}
.foot a:hover {{ color: var(--color-accent); }}
</style>
</head>
<body>
<div class="page">

  <header class="head">
    <div>
      <div class="kicker">{kicker}</div>
      <h1>{title}</h1>
    </div>
    {lede_html}
  </header>

  <div class="scroller">
  <div class="canvas">

    <!-- GROUPS ============================================================ -->
{groups_block}

    <!-- EDGES ============================================================= -->
    <svg class="edges" viewBox="0 0 {canvas_w} {canvas_h}" aria-hidden="true">
      <defs>
        <marker id="ar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/>
        </marker>
        <marker id="open" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M1 1 L9 5 L1 9" fill="none" stroke="context-stroke" stroke-width="1.5"/>
        </marker>
      </defs>
{edges_block}
    </svg>

    <!-- NODES ============================================================= -->
{nodes_block}

{legend_canvas_html}

  </div>
  </div>

  <div class="legend">
    <span><span class="sw"></span>primary flow</span>
    <span><span class="sw n"></span>internal</span>
    <span><span class="sw n dash"></span>dev / async</span>
  </div>

  <div class="foot">
    <span>{title}</span>
    <span>{html.escape(credits)} · made with Horus</span>
  </div>

</div>
</body>
</html>
"""
