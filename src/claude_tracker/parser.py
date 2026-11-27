"""Read Claude Code transcripts (~/.claude/projects/**/*.jsonl) into usage records."""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Record:
    ts: datetime  # local time
    session: str
    project: str
    model: str
    input: int
    output: int
    cache_write: int
    cache_read: int
    web_searches: int


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"


def _project_name(cwd: str | None, folder: str) -> str:
    if cwd:
        return Path(cwd).name or cwd
    return folder.lstrip("-").split("-")[-1] or folder


CACHE_VERSION = 1
_files: dict[str, dict] = {}  # path -> {"offset": int, "recs": [row, ...]}
_loaded = False
_lock = threading.Lock()


def _cache_path() -> Path:
    return Path.home() / ".cache" / "claude-tracker" / "cache.json"


def _load_disk() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        d = json.loads(_cache_path().read_text())
        if d.get("v") == CACHE_VERSION:
            _files.update(d["files"])
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass


def _save_disk() -> None:
    p = _cache_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": CACHE_VERSION, "files": _files}))
        tmp.replace(p)
    except OSError:
        pass


def _parse_line(line: str, f: Path):
    """Return a cache row [key, ts_iso, session, project, model, in, out, cw, cr, ws] or None."""
    if '"usage"' not in line:
        return None
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("type") != "assistant":
        return None
    m = d.get("message")
    u = m.get("usage") if isinstance(m, dict) else None
    if not isinstance(u, dict) or m.get("model") in (None, "<synthetic>") or "timestamp" not in d:
        return None
    st = u.get("server_tool_use") if isinstance(u.get("server_tool_use"), dict) else {}
    return [f"{m.get('id')}:{d.get('requestId')}" if m.get("id") else None,
            d["timestamp"], d.get("sessionId") or f.stem, _project_name(d.get("cwd"), f.parent.name),
            m["model"], u.get("input_tokens") or 0, u.get("output_tokens") or 0,
            u.get("cache_creation_input_tokens") or 0, u.get("cache_read_input_tokens") or 0,
            st.get("web_search_requests") or 0]


def _refresh_file(f: Path) -> bool:
    """Parse only the bytes appended since last time. Returns True if the cache changed."""
    try:
        size = f.stat().st_size
    except OSError:
        return False
    ent = _files.get(str(f))
    if ent and size == ent["offset"]:
        return False
    if not ent or size < ent["offset"]:  # new or truncated file
        ent = _files[str(f)] = {"offset": 0, "recs": []}
    try:
        with f.open("rb") as fh:
            fh.seek(ent["offset"])
            chunk = fh.read()
    except OSError:
        return False
    end = chunk.rfind(b"\n") + 1  # ignore a half-written last line
    for line in chunk[:end].decode("utf-8", "ignore").splitlines():
        row = _parse_line(line, f)
        if row:
            ent["recs"].append(row)
    ent["offset"] += end
    return True


def load_records(root: Path | None = None) -> list[Record]:
    root = root or claude_dir()
    if not root.exists():
        return []
    with _lock:
        _load_disk()
        paths = {str(f): f for f in root.rglob("*.jsonl")}
        changed = False
        for k in [k for k in _files if k.startswith(str(root)) and k not in paths]:
            del _files[k]
            changed = True
        for f in paths.values():
            changed |= _refresh_file(f)
        if changed:
            _save_disk()
        seen: set[str] = set()
        out: list[Record] = []
        for k, ent in _files.items():
            if k not in paths:
                continue
            for row in ent["recs"]:
                try:
                    key, ts, sess, proj, model, i, o, cw, cr, ws = row
                except (ValueError, TypeError):
                    continue
                if key:
                    if key in seen:
                        continue
                    seen.add(key)
                try:
                    t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
                except ValueError:
                    continue
                out.append(Record(t, sess, proj, model, i, o, cw, cr, ws))
    out.sort(key=lambda r: r.ts)
    return out
