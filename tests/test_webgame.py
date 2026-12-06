import os

from cg import webgame
from cg.config import Config


def test_reads_desk_secret_from_web_env(tmp_path):
    (tmp_path / ".env").write_text("PORT=8787\nCLUTTERGHAST_DESK_SECRET='abc123'\n")
    assert webgame.desk_secret(str(tmp_path)) == "abc123"
    assert webgame.desk_secret(str(tmp_path / "missing")) == "dev-secret-change-me"   # server default


def test_use_local_game_unless_another_url_is_chosen(tmp_path):
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "index.js").write_text("")
    web = str(tmp_path)
    assert webgame.should_run(Config(path=""), web, mock_game=False)
    assert not webgame.should_run(Config(path=""), web, mock_game=True)
    remote = Config(path="", game_url="https://example.org", set_keys={"game_url"})
    assert not webgame.should_run(remote, web, mock_game=False)
    assert not webgame.should_run(Config(path=""), str(tmp_path / "nope"), mock_game=False)


def test_configure_points_desk_at_local_game_and_relinks_when_game_changes(tmp_path):
    (tmp_path / ".env").write_text("CLUTTERGHAST_DESK_SECRET=s3\n")
    c = Config(path="", game_url="https://old.example", player_id="DEMO01", login_token="old")
    c.linked_game = "https://old.example"
    assert webgame.configure(c, str(tmp_path), 8787) is True          # needs a fresh link here
    assert c.game_url == "http://127.0.0.1:8787" and c.hd_secret == "s3"
    c.linked_game = c.game_url
    assert webgame.configure(c, str(tmp_path), 8787) is False
