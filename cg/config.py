"""One config for the whole program. Lives in config.json (gitignored)."""
import json
import os
from dataclasses import dataclass, field, asdict, fields

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


@dataclass
class Config:
    game_url: str = "http://127.0.0.1:8090"
    hd_secret: str = "dev-secret"
    player_id: str = ""
    login_token: str = ""
    linked_game: str = ""                # game_url the player above was linked on (relink if it changes)
    camera: str = ""                     # DroidCam URL or index; "" = mock
    frame_w: int = 64                    # sprite sheet frame size (confirm from Manus)
    frame_h: int = 64
    demo_dir: str = "~/ClutterghastDemo"
    ghost_size: int = 64                 # the art's native 64 px (creature is ~cursor-sized inside it)
    idle_s: float = 60.0                 # no input this long = you're away (--demo: 10)
    level_bands: list = field(default_factory=lambda: [15, 30, 45, 60, 80])
    dark_thresh: float = 35.0            # mean gray below this = covered camera
    var_thresh: float = 150.0            # gray variance below this = blank wall
    sim_thresh: float = 0.35             # similarity to calibration frame below this = not your desk
    watcher_port: int = 8000
    ghost_port: int = 8765
    path: str = field(default="", repr=False)
    set_keys: set = field(default_factory=set, repr=False)   # keys that came from config.json

    def save(self):
        """Write only what the file already had plus what changed, so new defaults still apply."""
        base = asdict(Config())
        d = {k: v for k, v in asdict(self).items()
             if k not in ("path", "set_keys") and (k in self.set_keys or v != base[k])}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)


def load(path=None):
    path = path or os.path.join(ROOT, "config.json")
    cfg = Config(path=path)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        names = {f.name for f in fields(Config)}
        for k, v in raw.items():
            k = k.lower()
            if k in names and k not in ("path", "set_keys"):
                setattr(cfg, k, v)
                cfg.set_keys.add(k)
    # env wins, so the secret can stay out of files entirely
    cfg.game_url = os.environ.get("GAME_URL", cfg.game_url).rstrip("/")
    cfg.hd_secret = os.environ.get("HD_SECRET", cfg.hd_secret)
    return cfg
