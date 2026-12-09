"""Application configuration and workspace paths."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_DIR = ROOT_DIR / "app"
ASSETS_DIR = APP_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
GENERIC_ICONS_DIR = ASSETS_DIR / "generic"
STATIC_DIR = APP_DIR / "static"
EXISTING_ICONS_DIR = ROOT_DIR / "icons"
ICON_CACHE_DIR = APP_DIR / "icon_cache"
OUTPUTS_DIR = ROOT_DIR / "outputs"
VENDOR_FETCH_ICONS = APP_DIR / "vendor" / "fetch_icons.py"

ENV_FILE = ROOT_DIR / ".env"

DEFAULT_CHAT_MODELS: tuple[str, ...] = (
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "claude-sonnet-5.5",
    "claude-haiku-5.5",
    "deepseek-v4.1-flash",
    "glm-5.3-flash",
)


def _reload_env() -> None:
    """Reload .env when present so edits take effect without server restart."""
    if ENV_FILE.is_file():
        load_dotenv(ENV_FILE, override=True)


_reload_env()


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def get_env_defaults() -> dict:
    """Return non-secret defaults from environment variables."""
    _reload_env()
    fmt = os.getenv("LLM_PROVIDER_FORMAT", "openai").strip().lower()
    if fmt not in ("openai", "anthropic"):
        fmt = "openai"
    default_url = (
        "https://api.anthropic.com"
        if fmt == "anthropic"
        else "https://api.openai.com/v1"
    )
    default_model = (
        "claude-3-5-sonnet-latest" if fmt == "anthropic" else "gpt-4.1-mini"
    )
    active_model = os.getenv("LLM_MODEL", default_model).strip() or default_model
    extra_models = [
        m.strip()
        for m in os.getenv("LLM_MODELS", "").split(",")
        if m.strip()
    ]
    models_list: list[str] = []
    for m in (*DEFAULT_CHAT_MODELS, *extra_models, active_model):
        if m and m not in models_list:
            models_list.append(m)

    return {
        "provider_format": fmt,
        "base_url": os.getenv("LLM_BASE_URL", default_url).strip() or default_url,
        "model": active_model,
        "available_models": models_list,
        "anthropic_version": os.getenv("LLM_ANTHROPIC_VERSION", "2023-06-01").strip()
        or "2023-06-01",
        "temperature": _float_env("LLM_TEMPERATURE", 0.2),
        "max_tokens": _int_env("LLM_MAX_TOKENS", 8192),
        "has_server_api_key": bool(os.getenv("LLM_API_KEY", "").strip()),
        "port": _int_env("PORT", 8080),
    }


def resolve_api_key(user_key: str, use_server_key: bool = False) -> str:
    """Resolve API key from user input, falling back to server env only when allowed."""
    cleaned = (user_key or "").strip()
    if cleaned:
        return cleaned
    if use_server_key:
        _reload_env()
        return os.getenv("LLM_API_KEY", "").strip()
    return ""
