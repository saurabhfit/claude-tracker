"""Opt-in LIVE plan usage, matching your account page (all Claude usage on your plan, not just Claude Code).

How it works (off by default): reads the login token Claude Code keeps in the macOS keychain
("Claude Code-credentials"; macOS asks you to allow it), and asks Anthropic's own server
(https://api.anthropic.com/api/oauth/usage) for your usage. The token is only held in memory, is sent only to
that one Anthropic host, and is never written to disk, logged or shown. We never touch the login ourselves: when it has
expired we run one tiny `claude -p` command (at most every 30 min) so Claude Code itself renews it, then retry.
NOTE: this endpoint is undocumented (found via community tools) and may change without notice; on any
failure we silently fall back to the status-line numbers.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from . import config, limits

URL = "https://api.anthropic.com/api/oauth/usage"
SERVICE = "Claude Code-credentials"
TTL = 120          # seconds between successful fetches
ERR_BACKOFF = 180  # seconds to wait after a failure
MAX_AGE = 600      # live data older than this is not shown as current
RENEW_COOLDOWN = 1800  # at most one automatic login renewal per 30 min
MODELS = (("seven_day_opus", "Weekly · Opus"), ("seven_day_sonnet", "Weekly · Sonnet"))

_lock = threading.Lock()
_s: dict = {"data": None, "at": 0.0, "err": None, "err_at": 0.0, "busy": False, "token": None, "exp": 0.0,
                "renew_at": 0.0, "renewing": False}


class LiveError(Exception):
    """Message is safe to show the user (never contains the token)."""


class LoginExpired(LiveError):
    """The Claude Code login is expired or rejected; Claude Code can renew it."""


def enabled() -> bool:
    return bool(config.get("live_usage"))


def set_enabled(on: bool) -> str:
    config.set("live_usage", bool(on))
    with _lock:
        _s.update(data=None, at=0.0, err=None, err_at=0.0, token=None, exp=0.0)
    if on:
        ensure_fresh()
        return ("Live account usage is ON. macOS may ask to let claude-tracker read the 'Claude Code-credentials' "
                "keychain item: choose Allow.")
    return "Live account usage is OFF."


def _keychain() -> str:
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-w"],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise LiveError("Keychain access timed out") from None
    if r.returncode != 0:
        raise LiveError("Claude Code login not found in the keychain, or access was denied")
    return r.stdout.strip()


def _token() -> str:
    now = time.time()
    if _s["token"] and _s["exp"] > now + 30:
        return _s["token"]
    try:
        o = json.loads(_keychain())["claudeAiOauth"]
        tok, exp = o["accessToken"], o.get("expiresAt")
    except (ValueError, KeyError, TypeError):
        raise LiveError("Couldn't read the Claude Code login (unexpected format)") from None
    exp = exp / 1000 if isinstance(exp, (int, float)) else 0
    if exp and exp < now:
        raise LoginExpired("Your Claude Code login has expired. Use Claude Code once to refresh it")
    _s["token"], _s["exp"] = tok, exp or now + 300
    return tok


def _fetch(token: str) -> dict:
    req = urllib.request.Request(URL, headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20",
                                               "User-Agent": "claude-tracker", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            _s["token"] = None
            raise LoginExpired("Anthropic rejected the login token. Use Claude Code once to refresh it") from None
        raise LiveError("Rate limited by Anthropic; will retry later" if e.code == 429
                        else f"Anthropic returned an error ({e.code})") from None
    except (urllib.error.URLError, OSError, TimeoutError):
        raise LiveError("Couldn't reach Anthropic (network)") from None
    except ValueError:
        raise LiveError("Unexpected response from Anthropic") from None
    if not isinstance(data, dict):
        raise LiveError("Unexpected response from Anthropic")
    return data


def _claude_bin() -> str | None:
    """Find the claude CLI; a menu bar app launched at login has a minimal PATH, so also try usual spots."""
    home = os.path.expanduser("~")
    dirs = [f"{home}/.local/bin", f"{home}/.claude/local", f"{home}/.npm-global/bin", "/opt/homebrew/bin", "/usr/local/bin"]
    return shutil.which("claude") or shutil.which("claude", path=os.pathsep.join(dirs))


def _renew() -> bool:
    """Ask Claude Code itself to renew its login by running one tiny prompt. Rate limited; never raises."""
    now = time.time()
    with _lock:
        if now - _s["renew_at"] < RENEW_COOLDOWN:
            return False
        _s.update(renew_at=now, renewing=True)
    try:
        exe = _claude_bin()
        if not exe:
            return False
        env = dict(os.environ, PATH=os.pathsep.join([os.path.dirname(exe), os.environ.get("PATH", "/usr/bin:/bin")]))
        with tempfile.TemporaryDirectory() as cwd:
            for extra in (["--model", "haiku"], []):
                try:
                    r = subprocess.run([exe, "-p", "reply with ok", *extra], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                       capture_output=True, timeout=90)
                except (OSError, subprocess.TimeoutExpired):
                    return False
                if r.returncode == 0:
                    with _lock:
                        _s.update(token=None, exp=0.0)
                    return True
        return False
    finally:
        _s["renewing"] = False


def _work() -> None:
    try:
        try:
            data = _fetch(_token())
        except LoginExpired:
            if not _renew():
                raise
            data = _fetch(_token())
        with _lock:
            _s.update(data=data, at=time.time(), err=None)
    except LiveError as e:
        with _lock:
            _s.update(err=str(e), err_at=time.time())
    except Exception:  # noqa: BLE001 - never leak details; never crash the app
        with _lock:
            _s.update(err="Unexpected error reading live usage", err_at=time.time())
    finally:
        _s["busy"] = False


def ensure_fresh() -> None:
    """Kick off a background refresh if due. Never blocks the caller."""
    if not enabled():
        return
    now = time.time()
    with _lock:
        if _s["busy"] or (_s["data"] and now - _s["at"] < TTL) or (_s["err"] and now - _s["err_at"] < ERR_BACKOFF):
            return
        _s["busy"] = True
    threading.Thread(target=_work, daemon=True).start()


def _win(w, weekly: bool, now: float) -> dict | None:
    if not isinstance(w, dict) or not isinstance(w.get("utilization"), (int, float)):
        return None
    resets = limits._epoch(w.get("resets_at"))
    expired = resets is not None and resets < now
    return {"pct": 0.0 if expired else float(w["utilization"]), "resets": limits._label(resets, weekly),
            "expired": expired}


def normalize(data: dict, age: int, now: float | None = None) -> dict | None:
    now = now or time.time()
    out: dict = {"age_s": age, "stale": age > MAX_AGE, "source": "live"}
    for key, weekly in (("five_hour", False), ("seven_day", True)):
        w = _win(data.get(key), weekly, now)
        if w:
            out[key] = w
    extra = []
    for key, name in MODELS:
        w = _win(data.get(key), True, now)
        if w:
            extra.append({"name": name, **w})
    if extra:
        out["models"] = extra
    return out if ("five_hour" in out or "seven_day" in out) else None


def best() -> dict | None:
    """Fresh live numbers if enabled and available, else None (caller falls back to the status-line data)."""
    ensure_fresh()
    with _lock:
        data, at = _s["data"], _s["at"]
    if not data or time.time() - at > MAX_AGE:
        return None
    return normalize(data, int(time.time() - at))


def status() -> dict:
    if not enabled():
        return {"enabled": False, "state": "off", "message": ""}
    with _lock:
        ok, err, busy = bool(_s["data"]) and time.time() - _s["at"] <= MAX_AGE, _s["err"], _s["busy"]
    if ok:
        return {"enabled": True, "state": "ok", "message": ""}
    if err:
        return {"enabled": True, "state": "error", "message": err}
    return {"enabled": True, "state": "waiting", "message": ("Renewing the Claude Code login…" if _s["renewing"] else "Waiting for keychain permission or first reading…") if busy else ""}
