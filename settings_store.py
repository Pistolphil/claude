import json
import os
import tempfile
import threading
from copy import deepcopy
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "settings.json"

DEFAULTS = {
    "discord": {"webhook_url": ""},
    "consent": {"accepted": False, "accepted_at": None, "reference": ""},
}

_lock = threading.Lock()


def _deep_merge(base: dict, overlay: dict) -> dict:
    out = deepcopy(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    with _lock:
        if not CONFIG_PATH.exists():
            return deepcopy(DEFAULTS)
        try:
            data = json.loads(CONFIG_PATH.read_text())
            if not isinstance(data, dict):
                return deepcopy(DEFAULTS)
        except (OSError, json.JSONDecodeError):
            return deepcopy(DEFAULTS)
        return _deep_merge(DEFAULTS, data)


def save(cfg: dict) -> None:
    merged = _deep_merge(DEFAULTS, cfg)
    with _lock:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".settings.", suffix=".tmp", dir=str(CONFIG_PATH.parent)
        )
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(merged, f, indent=2)
            os.replace(tmp_path, CONFIG_PATH)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        if os.name == "posix":
            try:
                os.chmod(CONFIG_PATH, 0o600)
            except OSError:
                pass


def update(section: str, patch: dict) -> dict:
    cfg = load()
    section_cfg = cfg.get(section, {})
    if not isinstance(section_cfg, dict):
        section_cfg = {}
    section_cfg = _deep_merge(section_cfg, patch)
    cfg[section] = section_cfg
    save(cfg)
    return section_cfg
