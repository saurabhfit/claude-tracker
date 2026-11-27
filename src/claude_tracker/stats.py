"""Aggregate usage records into dashboard stats."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from datetime import datetime, timedelta

from . import limits
from .parser import Record, load_records

# USD per million tokens: (input, output). Cache write = 1.25x input, read = 0.1x input.
# Rough API-equivalent list prices -- an ESTIMATE, not what a subscription is billed.
PRICES = {"opus": (15.0, 75.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0)}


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


def cost(r: Record, prices: dict | None = None) -> float:
    prices = prices or PRICES
    name = r.model.lower()
    fam = next((k for k in reversed(list(prices)) if k in name), "sonnet")
    pi, po = prices[fam]
    return (r.input * pi + r.output * po + r.cache_write * pi * 1.25 + r.cache_read * pi * 0.1) / 1e6


def total(r: Record) -> int:
    return r.input + r.output + r.cache_write + r.cache_read


def _bucket() -> dict:
    return {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "cost": 0.0, "messages": 0}


def _add(b: dict, r: Record, prices: dict) -> None:
    b["input"] += r.input
    b["output"] += r.output
    b["cache_write"] += r.cache_write
    b["cache_read"] += r.cache_read
    b["cost"] += cost(r, prices)
    b["messages"] += 1


def compute(days: int | None = 30, records: list[Record] | None = None) -> dict:
    records = load_records() if records is None else records
    now = datetime.now().astimezone()
    if days:
        cutoff = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        records = [r for r in records if r.ts >= cutoff]
    prices = _prices()
    totals, by_day = _bucket(), defaultdict(_bucket)
    by_model, by_project = defaultdict(_bucket), defaultdict(_bucket)
    by_hour = [0] * 24
    sessions: dict[str, dict] = {}
    for r in records:
        _add(totals, r, prices)
        _add(by_day[r.ts.strftime("%Y-%m-%d")], r, prices)
        _add(by_model[r.model], r, prices)
        _add(by_project[r.project], r, prices)
        by_hour[r.ts.hour] += total(r)
        s = sessions.setdefault(r.session, {**_bucket(), "project": r.project, "start": r.ts, "end": r.ts})
        _add(s, r, prices)
        s["end"] = r.ts
    # continuous day series
    series = []
    if records:
        d0 = records[0].ts.date() if not days else (now - timedelta(days=days - 1)).date()
        d = d0
        while d <= now.date():
            k = d.isoformat()
            series.append({"date": k, **by_day.get(k, _bucket())})
            d += timedelta(days=1)
    today = by_day.get(now.strftime("%Y-%m-%d"), _bucket())
    grand = lambda b: b["input"] + b["output"] + b["cache_write"] + b["cache_read"]
    ranked = lambda m: sorted(({"name": k, **v} for k, v in m.items()), key=lambda x: -x["cost"])
    sess_list = sorted(sessions.items(), key=lambda kv: kv[1]["end"], reverse=True)[:15]
    cache_den = totals["cache_read"] + totals["cache_write"] + totals["input"]
    return {
        "limits": limits.read(),
        "generated": now.strftime("%H:%M:%S"),
        "days": days,
        "totals": {**totals, "all": grand(totals), "sessions": len(sessions),
                   "cache_hit": (totals["cache_read"] / cache_den) if cache_den else 0},
        "today": {**today, "all": grand(today)},
        "series": series,
        "models": ranked(by_model),
        "projects": ranked(by_project)[:10],
        "hours": by_hour,
        "sessions": [{"id": k[:8], "project": v["project"], "start": v["start"].strftime("%b %d %H:%M"),
                      "minutes": round((v["end"] - v["start"]).total_seconds() / 60),
                      "tokens": grand(v), "cost": v["cost"], "messages": v["messages"]}
                     for k, v in sess_list],
    }
