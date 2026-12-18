from __future__ import annotations
import json
import os
import tempfile
import threading
from pathlib import Path

APP_DIR = Path.home() / "Library" / "Application Support" / "MacPilot"
CONFIG_PATH = APP_DIR / "config.json"

DEFAULT_DIRS = [
    str(Path.home() / "Documents" / "Models"),
    str(Path.home() / "Downloads"),
    str(Path.home() / "Models"),
]

# Requests are served from a thread pool and the frontend fires several calls
# at once, so every read-modify-write cycle goes through this lock.
_lock = threading.RLock()


def _default_config() -> dict:
    return {"model_dirs": list(DEFAULT_DIRS), "llama_server_path": "llama-server"}


def _normalize(data: object) -> dict:
    """Coerce whatever was on disk into the shape the rest of the app expects."""
    if not isinstance(data, dict):
        return _default_config()

    dirs = data.get("model_dirs")
    if not isinstance(dirs, list):
        dirs = DEFAULT_DIRS
    model_dirs = [str(Path(p).expanduser()) for p in dirs if isinstance(p, str) and p]

    path = data.get("llama_server_path")
    if not isinstance(path, str) or not path.strip():
        path = "llama-server"

    return {"model_dirs": model_dirs, "llama_server_path": path}


def load_config() -> dict:
    with _lock:
        try:
            raw = CONFIG_PATH.read_text(encoding="utf-8")
        except FileNotFoundError:
            data = _default_config()
            try:
                save_config(data)
            except OSError:
                pass
            return data
        except OSError:
            # Unreadable (permissions, IO error): keep running on defaults
            # rather than failing every request.
            return _default_config()

        try:
            data = _normalize(json.loads(raw))
        except ValueError:
            data = _default_config()
            try:
                save_config(data)
            except OSError:
                pass
        return data


def save_config(data: dict) -> None:
    """Write atomically so a crash mid-write cannot corrupt the config file."""
    with _lock:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=str(APP_DIR), prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, CONFIG_PATH)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
