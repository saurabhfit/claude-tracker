import json
import time

import pytest

from claude_tracker import limits, parser, stats


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    parser._files.clear()
    parser._loaded = False
    return tmp_path


def line(mid="m1", req="r1", ts="2026-01-01T10:00:00Z", model="claude-sonnet-x", i=10, o=20, cw=30, cr=40):
    return json.dumps({"type": "assistant", "timestamp": ts, "sessionId": "s1", "requestId": req, "cwd": "/a/proj",
                       "message": {"id": mid, "model": model,
                                   "usage": {"input_tokens": i, "output_tokens": o,
                                             "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}}}) + "\n"


def proj(home):
    d = home / ".claude" / "projects" / "p"
    d.mkdir(parents=True)
    return d / "a.jsonl"


def test_parse_dedupe_and_garbage(home):
    f = proj(home)
    f.write_text(line() + line() + "not json\n" + '{"type":"assistant","message":5}\n' + "[1,2]\n" + line("m2", "r2"))
    recs = parser.load_records()
    assert len(recs) == 2 and recs[0].project == "proj"
    assert (recs[0].input, recs[0].output, recs[0].cache_write, recs[0].cache_read) == (10, 20, 30, 40)


def test_incremental_and_partial_line(home):
    f = proj(home)
    f.write_text(line("m1", "r1"))
    assert len(parser.load_records()) == 1
    with f.open("a") as fh:
        fh.write(line("m2", "r2") + line("m3", "r3")[:30])  # last line half-written
    assert len(parser.load_records()) == 2
    with f.open("a") as fh:
        fh.write(line("m3", "r3")[30:])
    assert len(parser.load_records()) == 3
    parser._files.clear(); parser._loaded = False  # reload from disk cache
    assert len(parser.load_records()) == 3


def test_truncated_file_and_corrupt_cache(home):
    f = proj(home)
    f.write_text(line("m1", "r1") + line("m2", "r2"))
    parser.load_records()
    f.write_text(line("m9", "r9"))
    assert len(parser.load_records()) == 1
    parser._cache_path().write_text("{garbage")
    parser._files.clear(); parser._loaded = False
    assert len(parser.load_records()) == 1


def test_stats_and_price_override(home):
    f = proj(home)
    f.write_text(line(model="claude-opus-x", i=1_000_000, o=0, cw=0, cr=0))
    assert stats.compute(None)["totals"]["cost"] == pytest.approx(15.0)
    cfg = home / ".config" / "claude-tracker"
    cfg.mkdir(parents=True)
    (cfg / "prices.json").write_text(json.dumps({"opus": [1, 2]}))
    assert stats.compute(None)["totals"]["cost"] == pytest.approx(1.0)


def rl(five, seven, reset=3600):
    return {"five_hour": {"used_percentage": five, "resets_at": time.time() + reset},
            "seven_day": {"used_percentage": seven, "resets_at": time.time() + 86400}}


def test_limits_roundtrip_expired_and_stale(home):
    assert limits.read() is None
    limits.save(rl(4, 1))
    got = limits.read()
    assert got["five_hour"]["pct"] == 4 and got["seven_day"]["pct"] == 1 and not got["stale"]
    limits.save(rl(80, 1, reset=-10))  # window already rolled over
    assert limits.read()["five_hour"]["pct"] == 0
    p = limits._file()
    d = json.loads(p.read_text()); d["saved_at"] -= 4 * 3600; p.write_text(json.dumps(d))
    assert limits.read()["stale"]
    p.write_text("[]")
    assert limits.read() is None


def test_statusline_hook_install_uninstall(home):
    msg = limits.install_statusline()
    cfg = json.loads((home / ".claude" / "settings.json").read_text())
    assert "Installed" in msg and cfg["statusLine"]["command"].endswith("|| true")
    assert "Installed" in limits.install_statusline()  # idempotent
    limits.uninstall_statusline()
    assert "statusLine" not in json.loads((home / ".claude" / "settings.json").read_text())


def test_install_never_overwrites_existing_statusline(home):
    p = home / ".claude"; p.mkdir()
    (p / "settings.json").write_text(json.dumps({"statusLine": {"type": "command", "command": "mine.sh"}, "x": 1}))
    assert "already have" in limits.install_statusline()
    assert json.loads((p / "settings.json").read_text())["statusLine"]["command"] == "mine.sh"
    assert "isn't installed" in limits.uninstall_statusline()
