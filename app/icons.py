"""Icon resolver with local cache, vendored fetch_icons.py, and deterministic SVG fallbacks."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from app.config import (
    EXISTING_ICONS_DIR,
    GENERIC_ICONS_DIR,
    ICON_CACHE_DIR,
    VENDOR_FETCH_ICONS,
)
from app.models import DiagramSpec

ICON_EXTS = (".svg", ".png", ".webp", ".jpg", ".jpeg")

FALLBACK_GLYPHS = {
    "user": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>'
        '<circle cx="12" cy="7" r="4"/></svg>'
    ),
    "database": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<ellipse cx="12" cy="5" rx="9" ry="3"/>'
        '<path d="M3 5v14a9 3 0 0 0 18 0V5"/>'
        '<path d="M3 12a9 3 0 0 0 18 0"/></svg>'
    ),
    "queue": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
        '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>'
        '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>'
    ),
    "cloud": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>'
    ),
    "shield": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/></svg>'
    ),
    "bolt": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg>'
    ),
    "cube": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="#1e293b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>'
        '<path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg>'
    ),
}

SOURCE_CREDIT_NAMES = {
    "svgl": "svgl",
    "devicon": "devicon",
    "gilbarbara": "gilbarbara/logos",
    "lucide": "Lucide",
    "aws": "AWS Architecture Icons",
    "gcp": "Google Cloud product icons",
    "azure": "Azure Public Service Icons",
    "databricks": "Databricks artwork",
    "k8s": "Kubernetes Community Icons",
    "cncf": "CNCF Artwork",
    "generic": "Generic glyphs",
    "fallback": "Generic fallback glyphs",
}


def _find_icon_file(directory: Path, stem: str) -> Path | None:
    if not directory.exists():
        return None
    for ext in ICON_EXTS:
        cand = directory / f"{stem}{ext}"
        if cand.is_file():
            return cand
    return None


def _load_manifest(path: Path) -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _choose_fallback_svg(key: str, spec_str: str) -> str:
    text = f"{key} {spec_str}".lower()
    if any(w in text for w in ("user", "client", "browser", "device")):
        return FALLBACK_GLYPHS["user"]
    if any(w in text for w in ("db", "sql", "postgres", "mongo", "dynamo", "rds", "storage", "s3")):
        return FALLBACK_GLYPHS["database"]
    if any(w in text for w in ("queue", "sqs", "sns", "kafka", "rabbit", "event", "bus")):
        return FALLBACK_GLYPHS["queue"]
    if any(w in text for w in ("cloud", "aws", "gcp", "azure", "vpc", "cdn", "gateway", "apigw")):
        return FALLBACK_GLYPHS["cloud"]
    if any(w in text for w in ("auth", "shield", "iam", "waf", "kms", "vault", "security")):
        return FALLBACK_GLYPHS["shield"]
    if any(w in text for w in ("cache", "redis", "lambda", "func", "worker")):
        return FALLBACK_GLYPHS["bolt"]
    return FALLBACK_GLYPHS["cube"]


def _format_fetch_spec(key: str, spec_str: str) -> str:
    raw = spec_str.strip()
    if "=" in raw:
        left, right = raw.split("=", 1)
        if left == key:
            return raw
        return f"{key}={right}"
    if ":" in raw:
        left, right = raw.split(":", 1)
        if left == key:
            return raw
        return f"{key}:{right}"
    if raw == key:
        return key
    return f"{key}:{raw}"


def resolve_icons(spec: DiagramSpec, work_icons_dir: Path) -> tuple[dict, list[str]]:
    """Populate work_icons_dir with icon files for all icons in spec.

    Returns (manifest_dict, warnings_list).
    """
    work_icons_dir.mkdir(parents=True, exist_ok=True)
    ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    cache_manifest = _load_manifest(ICON_CACHE_DIR / "manifest.json")
    existing_manifest = _load_manifest(EXISTING_ICONS_DIR / "manifest.json")
    work_manifest: dict = {}
    warnings: list[str] = []

    to_fetch: list[tuple[str, str]] = []

    for ic in spec.icons:
        key = re.sub(r"[^A-Za-z0-9_-]+", "_", ic.key.strip()).strip("_") or "icon"
        # 1. Check ICON_CACHE_DIR -> EXISTING_ICONS_DIR -> GENERIC_ICONS_DIR
        found = False
        for src_dir, src_manifest, src_label in (
            (ICON_CACHE_DIR, cache_manifest, "cache"),
            (EXISTING_ICONS_DIR, existing_manifest, "workspace"),
            (GENERIC_ICONS_DIR, {}, "generic"),
        ):
            icon_file = _find_icon_file(src_dir, key)
            if icon_file:
                shutil.copy2(icon_file, work_icons_dir / icon_file.name)
                dark_file = _find_icon_file(src_dir, f"{key}_dark")
                if dark_file:
                    shutil.copy2(dark_file, work_icons_dir / dark_file.name)
                meta = dict(src_manifest.get(key) or {})
                meta.setdefault("file", icon_file.name)
                meta.setdefault("source", "generic" if src_label == "generic" else "cached")
                if dark_file:
                    meta["dark"] = dark_file.name
                work_manifest[key] = meta
                found = True
                break

        if not found:
            to_fetch.append((key, _format_fetch_spec(key, ic.spec)))

    if to_fetch and VENDOR_FETCH_ICONS.is_file():
        cmd = [sys.executable, str(VENDOR_FETCH_ICONS), str(work_icons_dir)] + [
            item[1] for item in to_fetch
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=35,
            )
            fetched_manifest = _load_manifest(work_icons_dir / "manifest.json")
            for k, v in fetched_manifest.items():
                work_manifest[k] = v
                cache_manifest[k] = v
                f_light = _find_icon_file(work_icons_dir, k)
                if f_light:
                    shutil.copy2(f_light, ICON_CACHE_DIR / f_light.name)
                f_dark = _find_icon_file(work_icons_dir, f"{k}_dark")
                if f_dark:
                    shutil.copy2(f_dark, ICON_CACHE_DIR / f_dark.name)
            (ICON_CACHE_DIR / "manifest.json").write_text(
                json.dumps(cache_manifest, indent=2), encoding="utf-8"
            )
            if proc.returncode != 0 and proc.stderr.strip():
                warnings.append(f"Icon fetcher note: {proc.stderr.strip().splitlines()[-1]}")
        except Exception as exc:
            warnings.append(f"Icon network fetch skipped/failed ({exc}); using fallback glyphs where needed.")

    # Guarantee every icon key has a file in work_icons_dir
    for ic in spec.icons:
        key = re.sub(r"[^A-Za-z0-9_-]+", "_", ic.key.strip()).strip("_") or "icon"
        if not _find_icon_file(work_icons_dir, key):
            svg_content = _choose_fallback_svg(key, ic.spec)
            fallback_path = work_icons_dir / f"{key}.svg"
            fallback_path.write_text(svg_content, encoding="utf-8")
            work_manifest[key] = {
                "file": fallback_path.name,
                "source": "fallback",
                "white_fill": False,
            }
            warnings.append(f"Icon '{key}' ({ic.spec}) fell back to generic glyph.")

    (work_icons_dir / "manifest.json").write_text(
        json.dumps(work_manifest, indent=2), encoding="utf-8"
    )
    return work_manifest, warnings


def format_icon_credits(manifest: dict) -> str:
    """Build footer credit string from manifest sources."""
    seen: list[str] = []
    for entry in manifest.values():
        if not isinstance(entry, dict):
            continue
        src = str(entry.get("source") or "").strip().lower()
        label = SOURCE_CREDIT_NAMES.get(src, src)
        if label and label not in seen:
            seen.append(label)
    if not seen:
        return "icons: Lucide / generic"
    return "icons: " + " / ".join(seen)
