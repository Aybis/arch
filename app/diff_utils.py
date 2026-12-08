"""Deterministic diff calculation between two DiagramSpec versions."""
from __future__ import annotations

from app.models import DiagramSpec, EdgeSpec, VersionDiff


def _edge_key(e: EdgeSpec) -> tuple[str, str]:
    return (e.source, e.target)


def _edge_display(e: EdgeSpec, node_names: dict[str, str]) -> str:
    src = node_names.get(e.source, e.source)
    dst = node_names.get(e.target, e.target)
    lbl = f" ({e.label})" if e.label.strip() else ""
    return f"{src} → {dst}{lbl}"


def compute_spec_diff(
    base: DiagramSpec,
    target: DiagramSpec,
    *,
    from_id: str,
    from_version: int,
    to_id: str,
    to_version: int,
) -> VersionDiff:
    """Compute human-readable structural diff between two DiagramSpec revisions."""
    nodes_added: list[str] = []
    nodes_removed: list[str] = []
    nodes_modified: list[str] = []

    base_nodes = {n.id: n for n in base.nodes}
    target_nodes = {n.id: n for n in target.nodes}

    for nid, tn in target_nodes.items():
        if nid not in base_nodes:
            role_part = f" ({tn.role})" if tn.role.strip() else ""
            nodes_added.append(f"{tn.name}{role_part}")
        else:
            bn = base_nodes[nid]
            changes: list[str] = []
            if bn.name != tn.name:
                changes.append(f"name '{bn.name}' → '{tn.name}'")
            if bn.role != tn.role:
                changes.append(f"role '{bn.role}' → '{tn.role}'")
            if bn.group_id != tn.group_id:
                changes.append(f"group '{bn.group_id or 'none'}' → '{tn.group_id or 'none'}'")
            if bn.icon != tn.icon:
                changes.append(f"icon '{bn.icon}' → '{tn.icon}'")
            if (bn.row, bn.col) != (tn.row, tn.col):
                changes.append(f"moved ({bn.row},{bn.col}) → ({tn.row},{tn.col})")
            if bn.tile_style != tn.tile_style:
                changes.append(f"tile '{bn.tile_style}' → '{tn.tile_style}'")
            if changes:
                nodes_modified.append(f"{tn.name}: {', '.join(changes)}")

    for nid, bn in base_nodes.items():
        if nid not in target_nodes:
            role_part = f" ({bn.role})" if bn.role.strip() else ""
            nodes_removed.append(f"{bn.name}{role_part}")

    groups_added: list[str] = []
    groups_removed: list[str] = []
    groups_modified: list[str] = []

    base_groups = {g.id: g for g in base.groups}
    target_groups = {g.id: g for g in target.groups}

    for gid, tg in target_groups.items():
        if gid not in base_groups:
            groups_added.append(f"{tg.label} [{tg.style}]")
        else:
            bg = base_groups[gid]
            g_changes: list[str] = []
            if bg.label != tg.label:
                g_changes.append(f"label '{bg.label}' → '{tg.label}'")
            if bg.style != tg.style:
                g_changes.append(f"style '{bg.style}' → '{tg.style}'")
            if bg.parent_id != tg.parent_id:
                g_changes.append(f"parent '{bg.parent_id or 'root'}' → '{tg.parent_id or 'root'}'")
            if bg.icon != tg.icon:
                g_changes.append(f"icon '{bg.icon}' → '{tg.icon}'")
            if g_changes:
                groups_modified.append(f"{tg.label}: {', '.join(g_changes)}")

    for gid, bg in base_groups.items():
        if gid not in target_groups:
            groups_removed.append(f"{bg.label} [{bg.style}]")

    edges_added: list[str] = []
    edges_removed: list[str] = []
    edges_modified: list[str] = []

    base_names = {n.id: n.name for n in base.nodes}
    target_names = {n.id: n.name for n in target.nodes}
    all_names = {**base_names, **target_names}

    # Group edges by (source, target) to support multi-edge pairs cleanly
    base_edge_buckets: dict[tuple[str, str], list[EdgeSpec]] = {}
    for e in base.edges:
        base_edge_buckets.setdefault(_edge_key(e), []).append(e)

    target_edge_buckets: dict[tuple[str, str], list[EdgeSpec]] = {}
    for e in target.edges:
        target_edge_buckets.setdefault(_edge_key(e), []).append(e)

    for key in set(base_edge_buckets) | set(target_edge_buckets):
        b_list = base_edge_buckets.get(key, [])
        t_list = target_edge_buckets.get(key, [])
        paired = min(len(b_list), len(t_list))
        for i in range(paired):
            be, te = b_list[i], t_list[i]
            e_changes: list[str] = []
            if be.label != te.label:
                e_changes.append(f"label '{be.label or '—'}' → '{te.label or '—'}'")
            if be.kind != te.kind:
                e_changes.append(f"kind '{be.kind}' → '{te.kind}'")
            if be.dashed != te.dashed:
                e_changes.append("dashed" if te.dashed else "solid")
            if e_changes:
                edges_modified.append(f"{_edge_display(te, all_names)}: {', '.join(e_changes)}")
        for te in t_list[paired:]:
            edges_added.append(_edge_display(te, all_names))
        for be in b_list[paired:]:
            edges_removed.append(_edge_display(be, all_names))

    metadata_changes: list[str] = []
    if base.title != target.title:
        metadata_changes.append(f"Title: '{base.title}' → '{target.title}'")
    if base.lede != target.lede:
        metadata_changes.append("Updated diagram description (lede)")
    if base.lang != target.lang:
        metadata_changes.append(f"Language: {base.lang} → {target.lang}")

    headline_parts: list[str] = []
    if nodes_added:
        headline_parts.append(f"+{len(nodes_added)} node" + ("s" if len(nodes_added) > 1 else ""))
    if nodes_removed:
        headline_parts.append(f"-{len(nodes_removed)} node" + ("s" if len(nodes_removed) > 1 else ""))
    if nodes_modified:
        headline_parts.append(f"~{len(nodes_modified)} node" + ("s" if len(nodes_modified) > 1 else ""))
    if groups_added:
        headline_parts.append(f"+{len(groups_added)} group" + ("s" if len(groups_added) > 1 else ""))
    if groups_removed:
        headline_parts.append(f"-{len(groups_removed)} group" + ("s" if len(groups_removed) > 1 else ""))
    if groups_modified:
        headline_parts.append(f"~{len(groups_modified)} group" + ("s" if len(groups_modified) > 1 else ""))
    if edges_added:
        headline_parts.append(f"+{len(edges_added)} edge" + ("s" if len(edges_added) > 1 else ""))
    if edges_removed:
        headline_parts.append(f"-{len(edges_removed)} edge" + ("s" if len(edges_removed) > 1 else ""))
    if edges_modified:
        headline_parts.append(f"~{len(edges_modified)} edge" + ("s" if len(edges_modified) > 1 else ""))
    if metadata_changes and not headline_parts:
        headline_parts.append("Metadata updated")
    elif base.title != target.title:
        headline_parts.append("title updated")

    headline = ", ".join(headline_parts) if headline_parts else "No structural changes"

    return VersionDiff(
        from_id=from_id,
        from_version=from_version,
        to_id=to_id,
        to_version=to_version,
        headline=headline,
        nodes_added=nodes_added,
        nodes_removed=nodes_removed,
        nodes_modified=nodes_modified,
        groups_added=groups_added,
        groups_removed=groups_removed,
        groups_modified=groups_modified,
        edges_added=edges_added,
        edges_removed=edges_removed,
        edges_modified=edges_modified,
        metadata_changes=metadata_changes,
    )
