"""Plan usage limits (Claude.ai 5-hour session + 7-day window).

Claude Code hands these numbers to its status line command as `rate_limits`. We register a tiny
status line command (`claude-tracker --statusline`) that saves them here; the app reads them back.
"""
from __future__ import annotations

import json
import os
import shlex
import sys
import time
from datetime import datetime
from pathlib import Path


STALE_AFTER_S = 10 * 60  # status-line numbers older than this are flagged as possibly out of date


def _dir() -> Path:
    return Path.home() / ".cache" / "claude-tracker"


def _file() -> Path:
    return _dir() / "limits.json"


def _epoch(v) -> float | None:
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e12 else float(v)
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def save(rate_limits: dict) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps({"saved_at": time.time(), "rate_limits": rate_limits}))
    tmp.replace(_file())


def _label(ts: float | None, weekly: bool) -> str:
    if ts is None:
        return ""
    d = datetime.fromtimestamp(ts)
    t = d.strftime("%I:%M %p").lstrip("0")
    return f"{d.strftime('%a')} {t}" if weekly else t


def read() -> dict | None:
    """Return {"five_hour": {...}, "seven_day": {...}, "age_s": n} or None if never captured."""
    try:
        raw = json.loads(_file().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("rate_limits"), dict):
        return None
    rl, now = raw["rate_limits"], time.time()
    age = int(now - raw.get("saved_at", now))
    out: dict = {"age_s": age, "stale": age > STALE_AFTER_S, "source": "claude-code"}
    for key, weekly in (("five_hour", False), ("seven_day", True)):
        w = rl.get(key)
        if not isinstance(w, dict) or not isinstance(w.get("used_percentage"), (int, float)):
            continue
        resets, pct = _epoch(w.get("resets_at")), float(w["used_percentage"])
        expired = resets is not None and resets < now  # window rolled over since we last heard
        out[key] = {"pct": 0.0 if expired else pct, "resets": _label(resets, weekly), "expired": expired}
    return out if len(out) > 3 else None


def statusline() -> None:
    """Entry point Claude Code runs: JSON on stdin -> save limits, print a short status line."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    if data.get("rate_limits"):
        save(data["rate_limits"])
    lim = read()
    parts = []
    if lim:
        if "five_hour" in lim:
            parts.append(f"5h {lim['five_hour']['pct']:.0f}%")
        if "seven_day" in lim:
            parts.append(f"7d {lim['seven_day']['pct']:.0f}%")
    print(" · ".join(parts))


def _settings() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "settings.json"


def install_statusline() -> str:
    p = _settings()
    try:
        cfg = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return f"Could not parse {p}; fix it first."
    # Fails silently (exit 0, no output) if claude-tracker was uninstalled, so Claude Code is never broken.
    cmd = f"{shlex.quote(sys.executable)} -m claude_tracker --statusline 2>/dev/null || true"
    cur = cfg.get("statusLine")
    if cur and "claude_tracker" not in json.dumps(cur):
        return (f"You already have a statusLine in {p}:\n  {cur}\nNot overwriting it. To chain, pipe "
                f"Claude's JSON into `{cmd}` from your own script.")
    cfg["statusLine"] = {"type": "command", "command": cmd}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2) + "\n")
    return f"Installed status line hook in {p}. Plan limits appear after your next Claude Code message."


def uninstall_statusline() -> str:
    p = _settings()
    try:
        cfg = json.loads(p.read_text())
    except (OSError, ValueError):
        return "Nothing to remove."
    if "claude_tracker" in json.dumps(cfg.get("statusLine", "")):
        del cfg["statusLine"]
        p.write_text(json.dumps(cfg, indent=2) + "\n")
        return f"Removed status line hook from {p}."
    return "Our status line hook isn't installed."


def hook_installed() -> bool:
    try:
        return "claude_tracker" in json.dumps(json.loads(_settings().read_text()).get("statusLine", ""))
    except (OSError, ValueError, AttributeError):
        return False
