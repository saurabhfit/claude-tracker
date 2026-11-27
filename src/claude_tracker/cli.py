from __future__ import annotations

import argparse
import fcntl
import sys
import time
import webbrowser
from pathlib import Path

from . import __version__, limits
from .server import start
from .stats import compute


def _fmt(n: int) -> str:
    for u, d in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= d:
            return f"{n / d:.1f}{u}"
    return str(n)


_lock_fh = None


def _single_instance() -> bool:
    global _lock_fh
    p = Path.home() / ".cache" / "claude-tracker"
    p.mkdir(parents=True, exist_ok=True)
    _lock_fh = open(p / "app.lock", "w")
    try:
        fcntl.flock(_lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(
        prog="claude-tracker",
        description="Claude Code usage tracker. With no options it runs in the menu bar; "
                    "click the icon and choose Open Dashboard.")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--browser", action="store_true", help="open the dashboard in your browser instead")
    ap.add_argument("--summary", action="store_true", help="print a text summary and exit")
    ap.add_argument("--days", type=int, default=30, help="days for --summary (default 30)")
    ap.add_argument("--install-statusline", action="store_true",
                    help="enable plan usage limits (adds a status line hook to Claude Code settings)")
    ap.add_argument("--uninstall-statusline", action="store_true", help="remove that hook")
    ap.add_argument("--install-login", action="store_true", help="start Claude Tracker automatically at login")
    ap.add_argument("--uninstall-login", action="store_true", help="stop starting at login")
    ap.add_argument("--enable-live-usage", action="store_true",
                    help="show your live account-wide plan usage (reads your Claude Code login from the keychain)")
    ap.add_argument("--disable-live-usage", action="store_true", help="turn live account usage off")
    ap.add_argument("--live-check", action="store_true", help="fetch live usage once and print percentages")
    ap.add_argument("--self-test", metavar="PNG", help=argparse.SUPPRESS)
    ap.add_argument("--statusline", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()

    if a.statusline:
        limits.statusline()
        return
    if a.install_statusline:
        print(limits.install_statusline())
        return
    if a.uninstall_statusline:
        print(limits.uninstall_statusline())
        return

    if a.enable_live_usage or a.disable_live_usage:
        from . import live

        print(live.set_enabled(a.enable_live_usage))
        return
    if a.live_check:
        from . import live

        try:
            data = live._fetch(live._token())
        except live.LiveError as e:
            sys.exit(f"Live usage failed: {e}")
        n = live.normalize(data, 0)
        for k in ("five_hour", "seven_day"):
            if n and k in n:
                print(f"{k}: {n[k]['pct']:.0f}% used, resets {n[k]['resets']}")
        for m in (n or {}).get("models", []):
            print(f"{m['name']}: {m['pct']:.0f}% used")
        return
    if a.install_login or a.uninstall_login:
        from . import login

        print(login.install() if a.install_login else login.uninstall())
        return

    if a.summary:
        s = compute(f"{a.days}d")
        t, lim = s["totals"], s["limits"]
        print(f"Claude Code usage, last {a.days} days")
        if lim:
            for k, name in (("five_hour", "session"), ("seven_day", "weekly ")):
                if k in lim:
                    print(f"  plan {name}  : {lim[k]['pct']:.0f}% used, resets {lim[k]['resets']}")
        print(f"  total tokens : {_fmt(t['all'])}  (in {_fmt(t['input'])}, out {_fmt(t['output'])}, "
              f"cache write {_fmt(t['cache_write'])}, cache read {_fmt(t['cache_read'])})")
        print(f"  est. cost    : ${t['cost']:.2f}   sessions: {t['sessions']}   requests: {t['requests']}")
        for m in s["models"]:
            print(f"  {m['name']:<28} ${m['cost']:.2f}")
        return

    if a.browser:
        _, url = start()
        webbrowser.open(url)
        print(f"Claude Tracker running at {url}  (Ctrl+C to quit)")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        return

    if sys.platform != "darwin":
        sys.exit("The menu bar app is Mac-only. Use --browser or --summary.")
    if a.self_test:
        from .menubar import run

        run(self_test=a.self_test)
        return
    if not _single_instance():
        print("Claude Tracker is already running (look for ✻ in your menu bar).")
        return
    from .menubar import run

    run()
