"""Inline bundled fonts and resolved icons into a self-contained diagram HTML file."""
from __future__ import annotations

import base64
import re
from pathlib import Path

from app.config import FONTS_DIR

MIME_MAP = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "webp": "image/webp",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def build_self_contained_html(
    draft_html: str,
    icons_dir: Path,
    fonts_dir: Path = FONTS_DIR,
) -> str:
    """Replace %%FONT_*%% and %%ICON_*%% tokens with base64 data URIs."""
    html_out = draft_html

    for token, filename in (
        ("%%FONT_DISPLAY%%", "Geist.woff2"),
        ("%%FONT_JBM%%", "JetBrainsMono.woff2"),
    ):
        if token in html_out:
            font_path = fonts_dir / filename
            if not font_path.is_file():
                raise FileNotFoundError(f"Missing bundled font: {font_path}")
            html_out = html_out.replace(token, _b64(font_path))

    for f in sorted(icons_dir.iterdir()):
        ext = f.suffix.lstrip(".").lower()
        if ext not in MIME_MAP or not f.is_file():
            continue
        token = f"%%ICON_{f.stem}%%"
        if token in html_out:
            data_uri = f"data:{MIME_MAP[ext]};base64,{_b64(f)}"
            html_out = html_out.replace(token, data_uri)

    leftover = sorted(set(re.findall(r"%%[A-Za-z0-9_-]+%%", html_out)))
    if leftover:
        raise RuntimeError(
            f"Unresolved template tokens in built HTML: {', '.join(leftover)}"
        )

    return html_out
