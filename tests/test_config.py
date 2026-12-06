import json
from cg import config

def test_load_reads_uppercase_keys_and_saves(tmp_path, monkeypatch):
    monkeypatch.delenv("GAME_URL", raising=False)
    monkeypatch.delenv("HD_SECRET", raising=False)
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"GAME_URL": "http://x:1/", "HD_SECRET": "s", "frame_w": 96}))
    cfg = config.load(str(p))
    assert cfg.game_url == "http://x:1" and cfg.hd_secret == "s" and cfg.frame_w == 96
    cfg.player_id = "DEMO01"
    cfg.save()
    assert config.load(str(p)).player_id == "DEMO01"


def test_save_does_not_pin_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("GAME_URL", raising=False)
    p = tmp_path / "config.json"
    cfg = config.load(str(p))
    cfg.player_id = "DEMO01"
    cfg.save()
    saved = json.loads(p.read_text())
    assert saved == {"player_id": "DEMO01"}       # a later default change (ghost_size...) still applies


def test_save_keeps_keys_the_user_set(tmp_path, monkeypatch):
    monkeypatch.delenv("GAME_URL", raising=False)
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"GAME_URL": "http://127.0.0.1:8090", "frame_w": 64}))
    cfg = config.load(str(p))
    cfg.player_id = "X"
    cfg.save()
    saved = json.loads(p.read_text())
    assert saved["game_url"] == "http://127.0.0.1:8090" and saved["frame_w"] == 64 and saved["player_id"] == "X"
