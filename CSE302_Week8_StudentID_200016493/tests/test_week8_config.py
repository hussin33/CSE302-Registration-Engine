"""Week 8: the configuration example can replace the simulation settings without code changes (NFR-04)."""
import json
import os

from regsys import db, seed, service

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "config", "settings.example.json")
DEFAULT = os.path.join(ROOT, "data", "settings.json")


def test_settings_example_matches_default():
    assert json.load(open(EXAMPLE)) == json.load(open(DEFAULT))


def test_other_settings_file_is_used(tmp_path, monkeypatch):
    cfg = json.load(open(EXAMPLE))
    cfg["max_credits"] = 2                      # smaller than one 3-credit course
    f = tmp_path / "my_settings.json"
    f.write_text(json.dumps(cfg))
    monkeypatch.setenv("REGSYS_SETTINGS", str(f))
    con, *_ = seed.build(str(tmp_path / "t.db"))
    assert db.get_policy(con)["max_credits"] == 2
    r = service.register(con, "S-002", "CSE302-1")
    assert r.decision.codes() == ["CREDIT_LIMIT"]
