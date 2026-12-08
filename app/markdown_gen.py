"""Markdown architecture report generator."""
from __future__ import annotations

from app.icons import format_icon_credits
from app.models import DiagramSpec


def _esc_md(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def generate_markdown(spec: DiagramSpec, meta: dict, manifest: dict) -> str:
    """Create a structured Markdown document referencing all generated diagram files."""
    groups_by_id = {g.id: g.label for g in spec.groups}
    nodes_by_id = {n.id: n.name for n in spec.nodes}
    version = meta.get("version", 1)
    parent_id = meta.get("parent_id")
    history = meta.get("conversation_history") or []
    ref_images = meta.get("reference_images") or []

    meta_parts = [
        f"**Version:** `v{version}`",
        f"**Kicker:** `{spec.kicker}`",
        f"**Provider:** `{meta.get('provider_format', 'manual')}`",
        f"**Model:** `{meta.get('model', 'manual')}`",
        f"**Generated:** `{meta.get('created_at', '')}`",
    ]
    if parent_id:
        meta_parts.append(f"**Refined from:** `{parent_id}`")
    if ref_images:
        ref_names = ", ".join(
            f"`{r.get('name', 'image')}`" if isinstance(r, dict) else f"`{getattr(r, 'name', 'image')}`"
            for r in ref_images
        )
        meta_parts.append(f"**References:** {ref_names}")

    lines: list[str] = [
        f"# {spec.title}",
        "",
        f"> {spec.lede}" if spec.lede.strip() else "",
        "",
        " · ".join(meta_parts),
        "",
        "## Diagram Previews",
        "",
        "### Light Theme",
        f"![{spec.title} (Light)](./diagram.png)",
        "",
        "### Dark Theme",
        f"![{spec.title} (Dark)](./diagram-dark.png)",
        "",
        "### Exported Artifacts",
        "- [Interactive HTML](./diagram.html)",
        "- [PNG Image (Light)](./diagram.png)",
        "- [PNG Image (Dark)](./diagram-dark.png)",
        "- [Vector SVG (Light)](./diagram.svg)",
        "- [Vector SVG (Dark)](./diagram-dark.svg)",
        "- [Diagram Spec JSON](./spec.json)",
        "",
    ]

    if spec.architecture_summary.strip():
        lines.extend([
            "## Architecture Overview",
            "",
            spec.architecture_summary.strip(),
            "",
        ])

    if spec.business_summary.strip():
        lines.extend(["## In Plain Words", "", spec.business_summary.strip(), ""])

    if spec.reasoning.strip() or spec.change_notes:
        lines.extend(["## AI Reasoning", ""])
        if spec.reasoning.strip():
            lines.extend([spec.reasoning.strip(), ""])
        for note in spec.change_notes:
            if note.strip():
                lines.append(f"- {note.strip()}")
        lines.append("")

    if spec.key_flows:
        lines.extend(["## Key Flows", ""])
        for flow in spec.key_flows:
            text = flow.strip()
            if text:
                if text.startswith(("-", "*")):
                    lines.append(text)
                else:
                    lines.append(f"- {text}")
                idx = spec.key_flows.index(flow)
                if idx < len(spec.flow_reasons) and spec.flow_reasons[idx].strip():
                    lines.append(f"  - *Why:* {spec.flow_reasons[idx].strip()}")
        lines.append("")

    if spec.groups:
        lines.extend([
            "## Groups / Boundaries",
            "",
            "| Group | Style | Parent |",
            "|---|---|---|",
        ])
        for g in spec.groups:
            parent_lbl = groups_by_id.get(g.parent_id or "", "—")
            lines.append(f"| {_esc_md(g.label)} | `{_esc_md(g.style)}` | {_esc_md(parent_lbl)} |")
        lines.append("")

    lines.extend([
        "## Components",
        "",
        "| Component | Role | What it does | Why chosen | Group | Icon Key |",
        "|---|---|---|---|---|---|",
    ])
    for n in spec.nodes:
        grp_lbl = groups_by_id.get(n.group_id or "", "—")
        lines.append(
            f"| {_esc_md(n.name)} | {_esc_md(n.role or '—')} | {_esc_md(n.description or '—')} | {_esc_md(n.reason or '—')} | {_esc_md(grp_lbl)} | `{_esc_md(n.icon)}` |"
        )
    lines.append("")

    if spec.edges:
        lines.extend([
            "## Connections",
            "",
            "| From | To | Label | Kind |",
            "|---|---|---|---|",
        ])
        for e in spec.edges:
            src_name = nodes_by_id.get(e.source, e.source)
            dst_name = nodes_by_id.get(e.target, e.target)
            kind = f"{e.kind} (dashed)" if e.dashed else e.kind
            lines.append(
                f"| {_esc_md(src_name)} | {_esc_md(dst_name)} | {_esc_md(e.label or '—')} | `{kind}` |"
            )
        lines.append("")

    diff_data = meta.get("diff_from_parent")
    if isinstance(diff_data, dict):
        from_v = diff_data.get("from_version", "?")
        headline = diff_data.get("headline", "")
        lines.extend([f"## Changes from v{from_v}", ""])
        if headline:
            lines.append(f"**Summary:** {headline}")
            lines.append("")
        diff_sections = (
            ("nodes_added", "Added components"),
            ("nodes_removed", "Removed components"),
            ("nodes_modified", "Updated components"),
            ("groups_added", "Added groups"),
            ("groups_removed", "Removed groups"),
            ("groups_modified", "Updated groups"),
            ("edges_added", "Added connections"),
            ("edges_removed", "Removed connections"),
            ("edges_modified", "Updated connections"),
            ("metadata_changes", "Metadata changes"),
        )
        for field, label in diff_sections:
            vals = diff_data.get(field) or []
            if vals:
                lines.append(f"- **{label}:** " + "; ".join(_esc_md(str(v)) for v in vals))
        lines.append("")

    if len(history) > 1:
        lines.extend(["## Revision History", ""])
        for entry in history:
            v = entry.get("version", "?") if isinstance(entry, dict) else getattr(entry, "version", "?")
            p = entry.get("prompt", "") if isinstance(entry, dict) else getattr(entry, "prompt", "")
            rnames = entry.get("reference_names", []) if isinstance(entry, dict) else getattr(entry, "reference_names", [])
            ref_suffix = f" *(refs: {', '.join(rnames)})*" if rnames else ""
            lines.append(f"- **v{v}**: {_esc_md(p)}{ref_suffix}")
        lines.append("")

    credits = format_icon_credits(manifest)
    lines.extend([
        "---",
        f"*{credits} · made with Horus*",
        "",
    ])

    return "\n".join(line for line in lines if line is not None)
