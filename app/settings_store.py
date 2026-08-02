"""Simple .env updates for user-friendly settings (Grok API key)."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import ROOT, get_settings


def _env_path() -> Path:
    return ROOT / ".env"


def upsert_env_var(key: str, value: str) -> None:
    path = _env_path()
    if not path.exists():
        example = ROOT / ".env.example"
        if example.exists():
            path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            path.write_text("", encoding="utf-8")

    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    line = f"{key}={value}"
    if pattern.search(text):
        text = pattern.sub(line, text)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += line + "\n"
    path.write_text(text, encoding="utf-8")


def save_xai_api_key(api_key: str) -> dict:
    api_key = (api_key or "").strip()
    if not api_key:
        raise ValueError("API key cannot be empty")
    if " " in api_key and len(api_key.split()) >= 12:
        raise ValueError("That looks like a seed phrase. Paste only your xAI API key.")
    upsert_env_var("XAI_API_KEY", api_key)
    # Clear cached settings so next request sees the new key
    get_settings.cache_clear()
    s = get_settings()
    return {
        "ok": True,
        "has_xai": s.has_xai,
        "message": "Grok key saved. Brain status should show connected after refresh.",
    }


def mask_key(key: str) -> str:
    if not key or len(key) < 8:
        return "(not set)"
    return key[:4] + "…" + key[-4:]
