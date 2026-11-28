"""Aggregate usage records into dashboard stats."""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from . import config, limits, live, login
from .parser import Record, load_records

# USD per million tokens: (input, output). Cache write = 1.25x input, read = 0.1x input.
# Rough API-equivalent list prices -- an ESTIMATE, not what a subscription is billed.
PRICES = {"opus": (15.0, 75.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0)}
RANGES = ("1h", "8h", "24h", "7d", "14d", "30d", "1y", "all")


def _prices() -> dict:
    """Built-in prices, overridable via ~/.config/claude-tracker/prices.json:
    {"opus": [15, 75], "my-model-substring": [input_per_M, output_per_M]}"""
    p = dict(PRICES)
    try:
        for k, v in json.loads((Path.home() / ".config" / "claude-tracker" / "prices.json").read_text()).items():
            if isinstance(v, list) and len(v) == 2:
                p[k.lower()] = (float(v[0]), float(v[1]))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return p


def cost_parts(r: Record, prices: dict | None = None) -> tuple[float, float, float, float]:
    """(input, cache write, cache read, output) cost in USD."""
    prices = prices or PRICES
    name = r.model.lower()
    fam = next((k for k in reversed(list(prices)) if k in name), "sonnet")
    pi, po = prices[fam]
    return (r.input * pi / 1e6, r.cache_write * pi * 1.25 / 1e6, r.cache_read * pi * 0.1 / 1e6, r.output * po / 1e6)


def cost(r: Record, prices: dict | None = None) -> float:
    return sum(cost_parts(r, prices))


def total(r: Record) -> int:
    return r.input + r.output + r.cache_write + r.cache_read


def _bucket() -> dict:
    return {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "cost": 0.0, "requests": 0,
            "c_in": 0.0, "c_cw": 0.0, "c_cr": 0.0, "c_out": 0.0}


def _add(b: dict, r: Record, parts: tuple) -> None:
    b["input"] += r.input
    b["output"] += r.output
    b["cache_write"] += r.cache_write
    b["cache_read"] += r.cache_read
    b["requests"] += 1
    b["c_in"] += parts[0]
    b["c_cw"] += parts[1]
    b["c_cr"] += parts[2]
    b["c_out"] += parts[3]
    b["cost"] += sum(parts)


def _fin(b: dict) -> dict:
    b["all"] = b["input"] + b["output"] + b["cache_write"] + b["cache_read"]
    den = b["cache_read"] + b["cache_write"] + b["input"]
    b["cache_hit"] = b["cache_read"] / den if den else 0
    return b


def _time(d: datetime) -> str:
    return d.strftime("%I:%M %p").lstrip("0")


def _window(rng: str, now: datetime, first: datetime | None) -> tuple[datetime, timedelta, str]:
    """Return (aligned start, bucket step, label kind) for a range like '8h', '30d', '1y', 'all'."""
    m = re.fullmatch(r"(\d+)([hdy])", rng)
    if m:
        n, u = int(m[1]), m[2]
        span = timedelta(hours=n) if u == "h" else timedelta(days=n * (365 if u == "y" else 1))
    else:  # "all"
        span = now - first if first else timedelta(days=30)
    hours = span.total_seconds() / 3600
    if hours <= 2:
        step = timedelta(minutes=5)
    elif hours <= 12:
        step = timedelta(minutes=30)
    elif hours <= 36:
        step = timedelta(hours=1)
    elif hours <= 120 * 24:
        step = timedelta(days=1)
    else:
        step = timedelta(days=7)
    start = now - span
    if step < timedelta(days=1):
        mins = int(step.total_seconds() // 60)
        start = start.replace(second=0, microsecond=0)
        start = start.replace(minute=start.minute - start.minute % mins if mins < 60 else 0)
    else:
        mid = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = (mid - timedelta(days=int(span.days) - 1)) if m and m[2] == "d" and step == timedelta(days=1) \
            else start.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, step, ("time" if step < timedelta(days=1) else "date")


def compute(rng: str = "30d", model: str | None = None, records: list[Record] | None = None) -> dict:
    rng = rng if rng == "all" or re.fullmatch(r"\d+[hdy]", rng or "") else "30d"
    everything = load_records() if records is None else records
    prices = _prices()
    now = datetime.now().astimezone()
    start, step, kind = _window(rng, now, everything[0].ts if everything else None)
    prev_start = start - (now - start)
    in_range = [r for r in everything if r.ts >= start]
    all_models = sorted({r.model for r in in_range})
    pick = (lambda rs: [r for r in rs if r.model == model]) if model else (lambda rs: rs)
    cur = pick(in_range)
    prev_recs = pick([r for r in everything if prev_start <= r.ts < start]) if rng != "all" else []

    totals, prev = _bucket(), _bucket()
    by_model, by_project = defaultdict(_bucket), defaultdict(_bucket)
    n_buckets = max(1, math.ceil((now - start) / step))
    series = [_bucket() | {"models": defaultdict(lambda: {"cost": 0.0, "all": 0, "requests": 0})} for _ in range(n_buckets)]
    sessions: dict[str, dict] = {}
    for r in cur:
        parts = cost_parts(r, prices)
        _add(totals, r, parts)
        _add(by_model[r.model], r, parts)
        _add(by_project[r.project], r, parts)
        i = min(n_buckets - 1, int((r.ts - start) / step))
        _add(series[i], r, parts)
        mm = series[i]["models"][r.model]
        mm["cost"] += sum(parts)
        mm["all"] += total(r)
        mm["requests"] += 1
        s = sessions.setdefault(r.session, {**_bucket(), "project": r.project, "start": r.ts, "end": r.ts})
        _add(s, r, parts)
        s["end"] = r.ts
    for r in prev_recs:
        _add(prev, r, cost_parts(r, prices))

    out_series = []
    for i, b in enumerate(series):
        t = start + step * i
        b["models"] = dict(b["models"])
        out_series.append({**_fin(b), "label": _time(t) if kind == "time" else t.strftime("%b %d"),
                           "full": t.strftime("%a %b %d, ") + _time(t) if kind == "time" else t.strftime("%a %b %d")})
    ranked = lambda m: sorted(({"name": k, **_fin(v)} for k, v in m.items()), key=lambda x: -x["cost"])
    models = ranked(by_model)
    sess_list = sorted(sessions.items(), key=lambda kv: kv[1]["end"], reverse=True)[:15]
    return {
        "range": rng, "model": model, "theme": config.theme(), "generated": now.strftime("%H:%M:%S"),
        "totals": {**_fin(totals), "sessions": len(sessions)},
        "prev": _fin(prev),
        "series": out_series,
        "model_names": [m["name"] for m in models],
        "all_models": all_models,
        "models": models,
        "projects": ranked(by_project)[:10],
        "sessions": [{"name": v["project"], "sub": f"{v['start'].strftime('%b %d')} {_time(v['start'])} · "
                      f"{round((v['end'] - v['start']).total_seconds() / 60)}m",
                      **_fin({k2: x for k2, x in v.items() if k2 not in ("start", "end", "project")})}
                     for k, v in sess_list],
        "limits": live.best() or limits.read(),
        "status": {"logs": bool(everything), "hook": limits.hook_installed(), "login": login.enabled(), "live": live.status()},
    }
