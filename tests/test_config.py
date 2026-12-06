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
