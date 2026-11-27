"""Start at login via a per-user LaunchAgent (no admin rights needed)."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "io.github.claude-tracker"


def _plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _exe() -> list[str]:
    return [sys.executable, "-m", "claude_tracker"]


def install() -> str:
    p = _plist()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(plistlib.dumps({"Label": LABEL, "ProgramArguments": _exe(), "RunAtLoad": True,
                                  "ProcessType": "Interactive"}))
    uid = str(os.getuid())
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(p)], capture_output=True, text=True)
    note = "" if r.returncode == 0 else f" (could not load it now: {r.stderr.strip()}; it will start at next login)"
    return f"Claude Tracker will now start at login.{note}"


def uninstall() -> str:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    p = _plist()
    if p.exists():
        p.unlink()
        return "Removed the start-at-login item."
    return "Start at login wasn't enabled."


def enabled() -> bool:
    return _plist().exists()
