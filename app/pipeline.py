"""End-to-end diagram generation pipeline producing HTML, PNG, SVG, and Markdown files."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.builder import build_self_contained_html
from app.config import OUTPUTS_DIR
from app.diff_utils import compute_spec_diff
from app.icons import resolve_icons
from app.layout import render_draft_html
from app.llm_client import explain_diagram_spec, generate_diagram_spec
from app.markdown_gen import generate_markdown
from app.models import (
    DiagramSpec,
    GenerateRequest,
    GenerationFile,
    ExplainRequest,
    GenerationRecord,
    ReferenceImage,
    RerenderRequest,
    RevisionEntry,
    SavedReference,
    VersionDiff,
)
from app.renderer import render_all_visuals

ALLOWED_OUTPUT_FILES: dict[str, tuple[str, str]] = {
    "diagram.png": ("png", "image/png"),
    "diagram-dark.png": ("png-dark", "image/png"),
    "diagram.svg": ("svg", "image/svg+xml"),
    "diagram-dark.svg": ("svg-dark", "image/svg+xml"),
    "diagram.html": ("html", "text/html; charset=utf-8"),
    "diagram.md": ("md", "text/markdown; charset=utf-8"),
    "spec.json": ("json", "application/json; charset=utf-8"),
}

BUNDLE_FILES = (
    "diagram.html",
    "diagram.png",
    "diagram-dark.png",
    "diagram.svg",
    "diagram-dark.svg",
    "diagram.md",
    "spec.json",
)

_RENDER_LOCK = asyncio.Lock()


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "diagram").lower()).strip("-")
    return slug[:36] or "diagram"


def _make_generation_id(title: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"{ts}_{_slugify(title)}_{suffix}"


def _build_file_list(gen_id: str, out_dir: Path) -> list[GenerationFile]:
    files: list[GenerationFile] = []
    for fname, (fmt, _) in ALLOWED_OUTPUT_FILES.items():
        p = out_dir / fname
        if p.is_file():
            files.append(
                GenerationFile(
                    name=fname,
                    format=fmt,
                    size_bytes=p.stat().st_size,
                    url=f"/api/generations/{gen_id}/files/{fname}",
                    download_url=f"/api/generations/{gen_id}/files/{fname}?download=1",
                )
            )
    return files


_REF_EXT_MAP = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _save_reference_images(
    gen_id: str, out_dir: Path, images: list[ReferenceImage] | None
) -> list[SavedReference]:
    if not images:
        return []
    refs_dir = out_dir / "_references"
    refs_dir.mkdir(parents=True, exist_ok=True)
    saved: list[SavedReference] = []
    for idx, img in enumerate(images, start=1):
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", (img.name or "reference").strip()).strip("._") or "reference"
        stem = Path(safe).stem[:40] or "reference"
        ext = _REF_EXT_MAP.get(img.media_type, ".png")
        saved_name = f"{idx:02d}_{stem}{ext}"
        raw_bytes = base64.b64decode(img.data_base64, validate=True)
        (refs_dir / saved_name).write_bytes(raw_bytes)
        saved.append(
            SavedReference(
                name=saved_name,
                media_type=img.media_type,
                url=f"/api/generations/{gen_id}/references/{saved_name}",
            )
        )
    return saved


async def materialize_spec(
    spec: DiagramSpec,
    out_dir: Path,
    *,
    gen_id: str,
    prompt: str,
    llm_meta: dict,
    parent_id: str | None = None,
    root_id: str | None = None,
    version: int = 1,
    prior_history: list[RevisionEntry] | None = None,
    reference_images: list[ReferenceImage] | None = None,
    parent_spec: DiagramSpec | None = None,
    parent_version: int | None = None,
) -> GenerationRecord:
    """Resolve icons, build HTML, render PNGs & SVGs, write Markdown & metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    icons_dir = out_dir / "_icons"
    saved_refs = _save_reference_images(gen_id, out_dir, reference_images)

    # 1. Save spec.json
    (out_dir / "spec.json").write_text(
        spec.model_dump_json(indent=2, by_alias=True), encoding="utf-8"
    )

    # 2. Resolve icons (runs fetch_icons.py if needed)
    manifest, warnings = await asyncio.to_thread(resolve_icons, spec, icons_dir)

    # 3. Generate draft HTML and self-contained HTML
    draft_html = render_draft_html(spec, manifest)
    (out_dir / "draft.html").write_text(draft_html, encoding="utf-8")

    built_html = build_self_contained_html(draft_html, icons_dir)
    html_path = out_dir / "diagram.html"
    html_path.write_text(built_html, encoding="utf-8")

    # 4. Render PNG (light+dark) and SVG (light+dark) via single-session Playwright
    async with _RENDER_LOCK:
        render_stats = await asyncio.to_thread(render_all_visuals, html_path, out_dir)

    # 5. Generate Markdown report & revision memory
    created_at = datetime.now(timezone.utc).isoformat()
    effective_root_id = root_id or gen_id
    conversation_history = [
        *(prior_history or []),
        RevisionEntry(
            generation_id=gen_id,
            version=version,
            prompt=prompt,
            created_at=created_at,
            reference_names=[r.name for r in saved_refs],
        ),
    ]
    diff_from_parent: VersionDiff | None = None
    if parent_spec is not None and parent_id:
        diff_from_parent = compute_spec_diff(
            parent_spec,
            spec,
            from_id=parent_id,
            from_version=parent_version or max(1, version - 1),
            to_id=gen_id,
            to_version=version,
        )

    meta_record = {
        "id": gen_id,
        "created_at": created_at,
        "title": spec.title,
        "prompt": prompt,
        "provider_format": llm_meta.get("provider_format", "manual"),
        "model": llm_meta.get("model", "manual"),
        "base_url": llm_meta.get("base_url", ""),
        "parent_id": parent_id,
        "root_id": effective_root_id,
        "version": version,
        "conversation_history": [entry.model_dump() for entry in conversation_history],
        "reference_images": [r.model_dump() for r in saved_refs],
        "diff_from_parent": diff_from_parent.model_dump() if diff_from_parent else None,
        "warnings": warnings,
        "render": render_stats,
    }
    md_text = generate_markdown(spec, meta_record, manifest)
    (out_dir / "diagram.md").write_text(md_text, encoding="utf-8")

    # 6. Write metadata.json (never stores api_key or base64 blobs)
    (out_dir / "metadata.json").write_text(
        json.dumps(meta_record, indent=2), encoding="utf-8"
    )

    return GenerationRecord(
        id=gen_id,
        created_at=created_at,
        title=spec.title,
        prompt=prompt,
        provider_format=meta_record["provider_format"],
        model=meta_record["model"],
        base_url=meta_record["base_url"],
        parent_id=parent_id,
        root_id=effective_root_id,
        version=version,
        conversation_history=conversation_history,
        reference_images=saved_refs,
        diff_from_parent=diff_from_parent,
        warnings=warnings,
        files=_build_file_list(gen_id, out_dir),
        bundle_zip_url=f"/api/generations/{gen_id}/bundle.zip",
        markdown=md_text,
        spec=spec,
    )


async def run_generation(req: GenerateRequest) -> GenerationRecord:
    """Generate DiagramSpec from prompt via LLM (fresh or refining parent), then materialize all formats."""
    parent_id: str | None = None
    root_id: str | None = None
    version = 1
    parent_version: int | None = None
    prior_history: list[RevisionEntry] = []
    parent_spec: DiagramSpec | None = None

    if req.parent_generation_id:
        parent = get_generation(req.parent_generation_id)
        parent_id = parent.id
        root_id = parent.root_id or parent.id
        parent_version = parent.version
        version = parent.version + 1
        prior_history = list(parent.conversation_history)
        if not prior_history and parent.prompt:
            prior_history = [
                RevisionEntry(
                    generation_id=parent.id,
                    version=parent.version,
                    prompt=parent.prompt,
                    created_at=parent.created_at,
                )
            ]
        parent_spec = req.base_spec or parent.spec

    regen_spec: DiagramSpec | None = None
    effective_req_prompt = req.prompt
    if req.regenerate_of and not req.parent_generation_id:
        prev = get_generation(req.regenerate_of)
        parent_id = prev.id
        root_id = prev.root_id or prev.id
        parent_version = prev.version
        version = prev.version + 1
        prior_history = list(prev.conversation_history)
        parent_spec = prev.spec
        regen_spec = prev.spec
        if not (req.prompt or "").strip():
            effective_req_prompt = prev.prompt

    spec, endpoint = await generate_diagram_spec(
        effective_req_prompt,
        req.llm,
        title_override=req.title_override,
        lang=req.lang,
        show_canvas_legend=req.show_canvas_legend,
        parent_spec=parent_spec if req.parent_generation_id else None,
        prior_history=prior_history,
        reference_images=req.reference_images,
        regenerate_from=regen_spec,
    )
    gen_id = _make_generation_id(spec.title)
    out_dir = OUTPUTS_DIR / gen_id
    effective_prompt = (effective_req_prompt or "").strip() or (
        f"Reference image diagram ({', '.join(i.name for i in req.reference_images)})"
    )
    return await materialize_spec(
        spec,
        out_dir,
        gen_id=gen_id,
        prompt=effective_prompt,
        llm_meta={
            "provider_format": req.llm.provider_format,
            "model": req.llm.model,
            "base_url": endpoint,
        },
        parent_id=parent_id,
        root_id=root_id,
        version=version,
        prior_history=prior_history,
        reference_images=req.reference_images,
        parent_spec=parent_spec,
        parent_version=parent_version,
    )


async def run_rerender(req: RerenderRequest) -> GenerationRecord:
    """Re-render a user-edited DiagramSpec directly without calling an LLM."""
    parent_id: str | None = None
    root_id: str | None = None
    version = 1
    parent_version: int | None = None
    prior_history: list[RevisionEntry] = []
    parent_spec: DiagramSpec | None = None

    if req.source_generation_id:
        try:
            parent = get_generation(req.source_generation_id)
            parent_id = parent.id
            root_id = parent.root_id or parent.id
            parent_version = parent.version
            version = parent.version + 1
            prior_history = list(parent.conversation_history)
            parent_spec = parent.spec
        except FileNotFoundError:
            pass

    gen_id = _make_generation_id(req.spec.title)
    out_dir = OUTPUTS_DIR / gen_id
    prompt = "Manual spec edit" if parent_id else "Manual spec render"
    return await materialize_spec(
        req.spec,
        out_dir,
        gen_id=gen_id,
        prompt=prompt,
        llm_meta={
            "provider_format": "manual-spec",
            "model": "spec-editor",
            "base_url": "",
        },
        parent_id=parent_id,
        root_id=root_id,
        version=version,
        prior_history=prior_history,
        parent_spec=parent_spec,
        parent_version=parent_version,
    )


def _validate_gen_id(gen_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", gen_id):
        raise FileNotFoundError("Invalid generation id.")
    gen_dir = (OUTPUTS_DIR / gen_id).resolve()
    if gen_dir.parent != OUTPUTS_DIR.resolve() or not gen_dir.is_dir():
        raise FileNotFoundError(f"Generation '{gen_id}' not found.")
    return gen_dir


def list_generations() -> list[dict]:
    """Return lightweight summary list of past generations sorted newest first."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    for entry in sorted(OUTPUTS_DIR.iterdir(), reverse=True):
        if not entry.is_dir():
            continue
        meta_path = entry / "metadata.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append(
            {
                "id": meta.get("id", entry.name),
                "created_at": meta.get("created_at", ""),
                "title": meta.get("title", entry.name),
                "provider_format": meta.get("provider_format", ""),
                "model": meta.get("model", ""),
                "parent_id": meta.get("parent_id"),
                "root_id": meta.get("root_id") or meta.get("id", entry.name),
                "version": meta.get("version", 1),
                "files": [f.model_dump() for f in _build_file_list(entry.name, entry)],
                "bundle_zip_url": f"/api/generations/{entry.name}/bundle.zip",
            }
        )
    return items


def get_generation(gen_id: str) -> GenerationRecord:
    gen_dir = _validate_gen_id(gen_id)
    meta_path = gen_dir / "metadata.json"
    spec_path = gen_dir / "spec.json"
    md_path = gen_dir / "diagram.md"

    if not meta_path.is_file() or not spec_path.is_file():
        raise FileNotFoundError(f"Generation '{gen_id}' is incomplete.")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    spec = DiagramSpec.model_validate_json(spec_path.read_text(encoding="utf-8"))
    md_text = md_path.read_text(encoding="utf-8") if md_path.is_file() else ""

    eff_id = meta.get("id", gen_id)
    eff_version = int(meta.get("version", 1) or 1)
    raw_history = meta.get("conversation_history")
    if isinstance(raw_history, list) and raw_history:
        history = [RevisionEntry.model_validate(item) for item in raw_history]
    else:
        history = [
            RevisionEntry(
                generation_id=eff_id,
                version=eff_version,
                prompt=meta.get("prompt", ""),
                created_at=meta.get("created_at", ""),
            )
        ]

    raw_refs = meta.get("reference_images") or []
    saved_refs = [SavedReference.model_validate(item) for item in raw_refs]
    parent_id = meta.get("parent_id")
    raw_diff = meta.get("diff_from_parent")
    diff_from_parent = VersionDiff.model_validate(raw_diff) if raw_diff else None
    if diff_from_parent is None and parent_id:
        try:
            parent_dir = _validate_gen_id(str(parent_id))
            parent_spec_path = parent_dir / "spec.json"
            parent_meta_path = parent_dir / "metadata.json"
            if parent_spec_path.is_file():
                parent_spec = DiagramSpec.model_validate_json(
                    parent_spec_path.read_text(encoding="utf-8")
                )
                parent_version = max(1, eff_version - 1)
                if parent_meta_path.is_file():
                    p_meta = json.loads(parent_meta_path.read_text(encoding="utf-8"))
                    parent_version = int(p_meta.get("version", parent_version) or parent_version)
                diff_from_parent = compute_spec_diff(
                    parent_spec,
                    spec,
                    from_id=str(parent_id),
                    from_version=parent_version,
                    to_id=eff_id,
                    to_version=eff_version,
                )
        except Exception:
            pass

    return GenerationRecord(
        id=eff_id,
        created_at=meta.get("created_at", ""),
        title=meta.get("title", spec.title),
        prompt=meta.get("prompt", ""),
        provider_format=meta.get("provider_format", ""),
        model=meta.get("model", ""),
        base_url=meta.get("base_url", ""),
        parent_id=meta.get("parent_id"),
        root_id=meta.get("root_id") or eff_id,
        version=eff_version,
        conversation_history=history,
        reference_images=saved_refs,
        diff_from_parent=diff_from_parent,
        warnings=meta.get("warnings", []),
        files=_build_file_list(gen_id, gen_dir),
        bundle_zip_url=f"/api/generations/{gen_id}/bundle.zip",
        markdown=md_text,
        spec=spec,
    )


def compare_generations(base_id: str, target_id: str) -> dict:
    """Return comparison payload (PNG/SVG URLs + VersionDiff) for any two generations."""
    base_rec = get_generation(base_id)
    target_rec = get_generation(target_id)
    diff = compute_spec_diff(
        base_rec.spec,
        target_rec.spec,
        from_id=base_rec.id,
        from_version=base_rec.version,
        to_id=target_rec.id,
        to_version=target_rec.version,
    )

    def _side_info(rec: GenerationRecord) -> dict:
        return {
            "id": rec.id,
            "version": rec.version,
            "title": rec.title,
            "prompt": rec.prompt,
            "created_at": rec.created_at,
            "model": rec.model,
            "provider_format": rec.provider_format,
            "png_light_url": f"/api/generations/{rec.id}/files/diagram.png",
            "png_dark_url": f"/api/generations/{rec.id}/files/diagram-dark.png",
            "svg_light_url": f"/api/generations/{rec.id}/files/diagram.svg",
            "svg_dark_url": f"/api/generations/{rec.id}/files/diagram-dark.svg",
            "lede": rec.spec.lede,
            "architecture_summary": rec.spec.architecture_summary,
            "key_flows": rec.spec.key_flows,
            "flow_reasons": rec.spec.flow_reasons,
            "business_summary": rec.spec.business_summary,
            "components": [
                {
                    "reason": n.reason,
                    "id": n.id,
                    "name": n.name,
                    "role": n.role,
                    "description": n.description,
                    "group": next((g.label for g in rec.spec.groups if g.id == n.group_id), ""),
                }
                for n in rec.spec.nodes
            ],
            "reasoning": rec.spec.reasoning,
            "change_notes": rec.spec.change_notes,
            "stats": {
                "nodes": len(rec.spec.nodes),
                "groups": len(rec.spec.groups),
                "edges": len(rec.spec.edges),
            },
        }

    return {
        "base": _side_info(base_rec),
        "target": _side_info(target_rec),
        "diff": diff.model_dump(),
    }


def get_generation_lineage(gen_id: str) -> tuple[str, list[dict]]:
    """Return all saved versions sharing the same root_id, sorted chronologically."""
    target = get_generation(gen_id)
    root_id = target.root_id or target.id

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    lineage: list[dict] = []
    specs_by_id: dict[str, DiagramSpec] = {}
    for entry in OUTPUTS_DIR.iterdir():
        if not entry.is_dir():
            continue
        meta_path = entry / "metadata.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        eid = meta.get("id", entry.name)
        eroot = meta.get("root_id") or eid
        if eroot == root_id or eid == root_id:
            spec_obj: DiagramSpec | None = None
            spec_path = entry / "spec.json"
            if spec_path.is_file():
                try:
                    spec_obj = DiagramSpec.model_validate_json(
                        spec_path.read_text(encoding="utf-8")
                    )
                    specs_by_id[eid] = spec_obj
                except Exception:
                    spec_obj = None

            raw_diff = meta.get("diff_from_parent") or {}
            diff_headline = raw_diff.get("headline", "") if isinstance(raw_diff, dict) else ""
            summary = ""
            reasoning = ""
            change_notes: list[str] = []
            stats = {"nodes": 0, "groups": 0, "edges": 0}
            if spec_obj is not None:
                reasoning = spec_obj.reasoning or ""
                summary = (
                    spec_obj.reasoning
                    or spec_obj.business_summary
                    or spec_obj.lede
                    or spec_obj.architecture_summary
                    or ""
                )
                change_notes = list(spec_obj.change_notes or [])
                stats = {
                    "nodes": len(spec_obj.nodes),
                    "groups": len(spec_obj.groups),
                    "edges": len(spec_obj.edges),
                }

            lineage.append(
                {
                    "id": eid,
                    "version": int(meta.get("version", 1) or 1),
                    "parent_id": meta.get("parent_id"),
                    "title": meta.get("title", eid),
                    "prompt": meta.get("prompt", ""),
                    "created_at": meta.get("created_at", ""),
                    "model": meta.get("model", ""),
                    "provider_format": meta.get("provider_format", ""),
                    "diff_headline": diff_headline,
                    "summary": summary,
                    "reasoning": reasoning,
                    "change_notes": change_notes,
                    "reference_images": meta.get("reference_images") or [],
                    "stats": stats,
                }
            )

    lineage.sort(key=lambda item: (item["version"], item["created_at"]))
    # Backfill diff_headline for older generations whose metadata lacked diff_from_parent
    for item in lineage:
        pid = item.get("parent_id")
        if not item["diff_headline"] and pid and pid in specs_by_id and item["id"] in specs_by_id:
            try:
                d = compute_spec_diff(
                    specs_by_id[pid],
                    specs_by_id[item["id"]],
                    from_id=pid,
                    from_version=max(1, item["version"] - 1),
                    to_id=item["id"],
                    to_version=item["version"],
                )
                item["diff_headline"] = d.headline
            except Exception:
                pass
    return root_id, lineage


def get_generation_file(gen_id: str, filename: str) -> tuple[Path, str]:
    if filename not in ALLOWED_OUTPUT_FILES:
        raise FileNotFoundError(f"Unsupported file '{filename}'.")
    gen_dir = _validate_gen_id(gen_id)
    file_path = (gen_dir / filename).resolve()
    if file_path.parent != gen_dir or not file_path.is_file():
        raise FileNotFoundError(f"File '{filename}' not found in '{gen_id}'.")
    _, media_type = ALLOWED_OUTPUT_FILES[filename]
    return file_path, media_type


def get_generation_reference(gen_id: str, ref_name: str) -> tuple[Path, str]:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", ref_name):
        raise FileNotFoundError(f"Invalid reference filename '{ref_name}'.")
    gen_dir = _validate_gen_id(gen_id)
    refs_dir = (gen_dir / "_references").resolve()
    ref_path = (refs_dir / ref_name).resolve()
    if ref_path.parent != refs_dir or not ref_path.is_file():
        raise FileNotFoundError(f"Reference image '{ref_name}' not found in '{gen_id}'.")
    ext = ref_path.suffix.lower()
    media_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    return ref_path, media_map.get(ext, "application/octet-stream")


def build_zip_bytes(gen_id: str) -> bytes:
    gen_dir = _validate_gen_id(gen_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in BUNDLE_FILES:
            fpath = gen_dir / fname
            if fpath.is_file():
                zf.write(fpath, arcname=fname)
    return buf.getvalue()


def delete_generation(gen_id: str) -> None:
    gen_dir = _validate_gen_id(gen_id)
    shutil.rmtree(gen_dir)


async def run_explain(gen_id: str, req: ExplainRequest) -> GenerationRecord:
    """Generate reasoning/plain-language explanation for an existing generation and persist it."""
    rec = get_generation(gen_id)
    gen_dir = _validate_gen_id(gen_id)
    parent_spec = None
    diff_text = ""
    if rec.parent_id:
        try:
            parent = get_generation(rec.parent_id)
            parent_spec = parent.spec
            if rec.diff_from_parent:
                d = rec.diff_from_parent.model_dump()
                diff_text = "\n".join(
                    f"{k}: {v}" for k, v in d.items() if isinstance(v, list) and v
                ) or rec.diff_from_parent.headline
        except FileNotFoundError:
            parent_spec = None

    data = await explain_diagram_spec(rec.spec, req.llm, parent_spec=parent_spec, diff_text=diff_text)
    spec = rec.spec
    if isinstance(data.get("business_summary"), str):
        spec.business_summary = data["business_summary"].strip()
    if isinstance(data.get("reasoning"), str):
        spec.reasoning = data["reasoning"].strip()
    notes = data.get("change_notes")
    if isinstance(notes, list):
        spec.change_notes = [str(n) for n in notes if str(n).strip()]
    fr = data.get("flow_reasons")
    if isinstance(fr, list):
        spec.flow_reasons = [str(x) for x in fr]
    descs = data.get("node_descriptions") if isinstance(data.get("node_descriptions"), dict) else {}
    reasons = data.get("node_reasons") if isinstance(data.get("node_reasons"), dict) else {}
    for n in spec.nodes:
        if str(descs.get(n.id, "")).strip():
            n.description = str(descs[n.id]).strip()
        if str(reasons.get(n.id, "")).strip():
            n.reason = str(reasons[n.id]).strip()

    (gen_dir / "spec.json").write_text(spec.model_dump_json(indent=2, by_alias=True), encoding="utf-8")
    meta_path = gen_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    manifest, _ = await asyncio.to_thread(resolve_icons, spec, gen_dir / "_icons")
    (gen_dir / "diagram.md").write_text(generate_markdown(spec, meta, manifest), encoding="utf-8")
    return get_generation(gen_id)
