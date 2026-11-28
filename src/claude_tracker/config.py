"""Tiny user config (~/.config/claude-tracker/config.json): live_usage on/off, theme."""
from __future__ import annotations

import json
from pathlib import Path

THEMES = ("dark", "glass-light")  # default: dark. Older saved values ("auto", "glass-dark") fall back to it


def _path() -> Path:
    return Path.home() / ".config" / "claude-tracker" / "config.json"


def load() -> dict:
    try:
        d = json.loads(_path().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get(key: str, default=None):
    return load().get(key, default)


def set(key: str, value) -> None:  # noqa: A001
    cfg = load()
    cfg[key] = value
    _path().parent.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(cfg, indent=2) + "\n")


def theme() -> str:
    t = get("theme", "dark")
    return t if t in THEMES else "dark"


def set_theme(t: str) -> str:
    if t not in THEMES:
        return "Unknown theme."
    set("theme", t)
    return f"Theme: {t}"
