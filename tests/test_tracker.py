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
    assert stats.compute("all")["totals"]["cost"] == pytest.approx(15.0)
    cfg = home / ".config" / "claude-tracker"
    cfg.mkdir(parents=True)
    (cfg / "prices.json").write_text(json.dumps({"opus": [1, 2]}))
    assert stats.compute("all")["totals"]["cost"] == pytest.approx(1.0)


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


def test_ranges_buckets_prev_and_model_filter(home):
    from datetime import datetime, timedelta, timezone
    f = proj(home)
    now = datetime.now(timezone.utc)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    f.write_text(line("a", "1", iso(now - timedelta(minutes=10)), "claude-opus-x", 100, 0, 0, 0)
                 + line("b", "2", iso(now - timedelta(hours=30)), "claude-sonnet-x", 50, 0, 0, 0)
                 + line("c", "3", iso(now - timedelta(days=40)), "claude-sonnet-x", 7, 0, 0, 0))
    h1, h24, d7, a = (stats.compute(r) for r in ("1h", "24h", "7d", "all"))
    assert h1["totals"]["requests"] == 1 and len(h1["series"]) >= 12
    assert h24["totals"]["requests"] == 1 and h24["prev"]["requests"] == 1  # the 30h-old request is "prior 24h"
    assert d7["totals"]["requests"] == 2 and len(d7["series"]) == 7
    assert a["totals"]["requests"] == 3 and a["prev"]["requests"] == 0
    only = stats.compute("all", model="claude-sonnet-x")
    assert only["totals"]["requests"] == 2 and only["model_names"] == ["claude-sonnet-x"]
    json.dumps(a)  # must be serialisable
    assert stats.compute("bogus")["range"] == "30d"


def test_server_guards(home):
    import urllib.error
    import urllib.request
    from claude_tracker import server
    srv, url = server.start()
    assert urllib.request.urlopen(url + "api/stats?range=8h").status == 200
    assert b"__TOKEN__" not in urllib.request.urlopen(url).read()
    for hdr, extra in ((({"Host": "evil.example.com"}), None), ({}, b'{"name":"login_on"}')):
        req = urllib.request.Request(url + ("api/action" if extra else "api/stats"), data=extra, headers=hdr)
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 403
    srv.shutdown()


def test_live_normalize_token_and_toggle(home, monkeypatch):
    from claude_tracker import live
    live._s.update(data=None, at=0.0, err=None, err_at=0.0, busy=False, token=None, exp=0.0)
    assert not live.enabled() and live.status()["state"] == "off"
    n = live.normalize({"five_hour": {"utilization": 11, "resets_at": "2999-01-01T00:00:00Z"},
                        "seven_day": {"utilization": 3.5, "resets_at": None},
                        "seven_day_opus": {"utilization": 20, "resets_at": "2999-01-01T00:00:00Z"},
                        "seven_day_sonnet": None}, age=5)
    assert n["five_hour"]["pct"] == 11 and n["source"] == "live" and not n["stale"]
    assert n["models"][0]["name"] == "Weekly · Opus" and len(n["models"]) == 1
    assert live.normalize({"junk": 1}, 0) is None
    gone = live.normalize({"five_hour": {"utilization": 90, "resets_at": "2000-01-01T00:00:00Z"}}, 0)
    assert gone["five_hour"]["pct"] == 0  # window already rolled over

    def kc(tok="SECRET-TOKEN", exp_ms=None):
        return json.dumps({"claudeAiOauth": {"accessToken": tok, "expiresAt": exp_ms or (time.time() + 3600) * 1000}})
    monkeypatch.setattr(live, "_keychain", lambda: kc())
    assert live._token() == "SECRET-TOKEN"
    live._s.update(token=None, exp=0.0)
    monkeypatch.setattr(live, "_keychain", lambda: kc(exp_ms=1000))
    with pytest.raises(live.LiveError) as e:
        live._token()
    assert "SECRET" not in str(e.value) and "expired" in str(e.value)
    monkeypatch.setattr(live, "_keychain", lambda: "not json")
    with pytest.raises(live.LiveError):
        live._token()

    monkeypatch.setattr(live, "ensure_fresh", lambda: None)  # don't hit the network in tests
    live.set_enabled(True)
    assert live.enabled() and live.status()["enabled"]
    assert "OFF" in live.set_enabled(False) and not live.enabled()
    cfg = home / ".config" / "claude-tracker" / "config.json"
    assert "SECRET" not in cfg.read_text()


def test_theme_config_api_and_page_injection(home):
    import urllib.request
    from claude_tracker import config, server
    assert config.theme() == "dark"
    assert config.set_theme("nope") == "Unknown theme." and config.theme() == "dark"
    for old in ("auto", "glass-dark"):  # themes from earlier versions fall back to the default
        config.set("theme", old)
        assert config.theme() == "dark"
    config.set_theme("glass-light")
    assert config.theme() == "glass-light" and stats.compute("24h")["theme"] == "glass-light"
    config.set("live_usage", True)  # themes and other settings must not clobber each other
    config.set_theme("dark"); config.set_theme("glass-light")
    assert config.get("live_usage") is True and config.theme() == "glass-light"
    srv, url = server.start()
    for page in ("", "popover"):
        html = urllib.request.urlopen(url + page).read().decode()
        assert 'data-theme="glass-light"' in html and "__THEME__" not in html
    tok = server.TOKEN
    req = urllib.request.Request(url + "api/action", data=b'{"name":"theme_dark"}', headers={"X-Token": tok})
    urllib.request.urlopen(req)
    assert config.theme() == "dark"
    srv.shutdown()


def test_live_auto_renews_expired_login(home, monkeypatch):
    from claude_tracker import live
    live._s.update(data=None, at=0.0, err=None, err_at=0.0, busy=False, token=None, exp=0.0, renew_at=0.0, renewing=False)
    state = {"expired": True, "renewed": 0}

    def tok():
        if state["expired"]:
            raise live.LoginExpired("expired")
        return "t"

    def renew_run(*a, **k):
        state["renewed"] += 1
        state["expired"] = False
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(live, "_token", tok)
    monkeypatch.setattr(live, "_fetch", lambda t: {"five_hour": {"utilization": 7, "resets_at": "2999-01-01T00:00:00Z"}})
    monkeypatch.setattr(live, "_claude_bin", lambda: "/bin/claude")
    monkeypatch.setattr(live.subprocess, "run", renew_run)
    live._work()
    assert state["renewed"] == 1 and live._s["data"] and live._s["err"] is None
    # cooldown: a second expiry within 30 min must not spawn claude again
    state["expired"] = True
    live._s.update(data=None)
    live._work()
    assert state["renewed"] == 1 and "expired" in live._s["err"]
