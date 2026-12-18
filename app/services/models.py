from __future__ import annotations
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import IO, Iterator, Optional

from .config import APP_DIR, load_config, save_config

LOG_PATH = APP_DIR / "llama-server.log"

# Scanning a large folder (e.g. ~/Downloads) takes a couple of seconds, and it
# used to run on every /api/models call, page switch and server start. Results
# are cached briefly; adding a directory invalidates the cache.
_SCAN_TTL = 10.0

# Folders that never contain hand-placed models but cost a lot to traverse.
# Other dot-directories are kept on purpose: LM Studio, for example, stores
# models under ~/.cache/lm-studio/models.
_SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__",
    ".venv", "venv", "site-packages",
    ".trash", ".spotlight-v100", ".fseventsd", ".documentrevisions-v100",
    ".temporaryitems", "photos library.photoslibrary",
}

# Directories that are either system-managed or so large that scanning them is
# never what the user meant. /Volumes itself is blocked, but drives below it
# (/Volumes/MyDisk/...) still work.
_EXACT_FORBIDDEN = [
    Path("/"),
    Path("/Volumes"),
    Path.home(),
]

_FORBIDDEN_PREFIXES = [
    Path("/System"),
    Path("/Library"),
    Path("/Applications"),
    Path("/usr"),
    Path("/bin"),
    Path("/sbin"),
    Path("/etc"),
    Path("/var"),
    Path("/private"),
    Path("/dev"),
    Path("/cores"),
    Path.home() / "Library",
    Path.home() / ".Trash",
]

_lock = threading.Lock()
_process: Optional[subprocess.Popen] = None
_process_model: Optional[str] = None
_process_log: Optional[IO[str]] = None

_scan_lock = threading.Lock()
_scan_cache: list[dict] = []
_scan_cached_at = 0.0


def _is_forbidden(path: Path) -> bool:
    if any(path == root for root in _EXACT_FORBIDDEN):
        return True
    return any(root == path or root in path.parents for root in _FORBIDDEN_PREFIXES)


def _iter_gguf(root: Path) -> Iterator[str]:
    """Walk `root` and yield .gguf files.

    Symlinks are followed (so a linked model folder still works) but every
    visited directory is tracked by inode, which stops symlink loops.
    """
    seen: set[tuple[int, int]] = set()
    stack = [str(root)]
    while stack:
        current = stack.pop()
        try:
            info = os.stat(current)
        except OSError:
            continue
        key = (info.st_dev, info.st_ino)
        if key in seen:
            continue
        seen.add(key)

        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir():  # follows symlinks
                            if entry.name.lower() in _SKIP_DIRS:
                                continue
                            stack.append(entry.path)
                        elif entry.name.lower().endswith(".gguf") and entry.is_file():
                            yield entry.path
                    except OSError:
                        continue
        except OSError:
            continue


def _collect_models() -> list[dict]:
    config = load_config()
    found: dict[str, dict] = {}
    for raw in config["model_dirs"]:
        root = Path(raw).expanduser()
        if not root.is_dir():
            continue
        for file_path in _iter_gguf(root):
            try:
                path = Path(file_path)
                resolved = str(path.resolve())
                found[resolved] = {
                    "name": path.name,
                    "path": resolved,
                    "size_bytes": path.stat().st_size,
                }
            except (OSError, RuntimeError):
                continue
    return sorted(found.values(), key=lambda item: item["name"].lower())


def scan_models(*, force: bool = False) -> list[dict]:
    global _scan_cache, _scan_cached_at

    now = time.monotonic()
    with _scan_lock:
        if not force and _scan_cache and now - _scan_cached_at < _SCAN_TTL:
            return list(_scan_cache)

    models = _collect_models()
    with _scan_lock:
        _scan_cache = models
        _scan_cached_at = time.monotonic()
        return list(models)


def _invalidate_scan_cache() -> None:
    global _scan_cache, _scan_cached_at
    with _scan_lock:
        _scan_cache = []
        _scan_cached_at = 0.0


def add_model_dir(path: str) -> dict:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        raise ValueError("Enter an absolute path, for example ~/Documents/Models.")
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError("The directory does not exist or is not a folder.")
    resolved = candidate.resolve()
    if _is_forbidden(resolved):
        raise ValueError("That directory is too broad or is a system folder. Pick a more specific folder such as ~/Documents/Models.")

    config = load_config()
    target = str(resolved)
    if target not in config["model_dirs"]:
        config["model_dirs"] = [*config["model_dirs"], target]
        save_config(config)
        _invalidate_scan_cache()
    return {"model_dirs": config["model_dirs"]}


def remove_model_dir(path: str) -> dict:
    config = load_config()
    target = str(Path(path).expanduser().resolve())
    remaining = [d for d in config["model_dirs"] if str(Path(d).expanduser().resolve()) != target]
    if len(remaining) == len(config["model_dirs"]):
        raise ValueError("That directory is not in the current list.")
    if not remaining:
        raise ValueError("At least one model directory must remain, otherwise models cannot be scanned.")
    config["model_dirs"] = remaining
    save_config(config)
    _invalidate_scan_cache()
    return {"model_dirs": config["model_dirs"]}


def configure_server(path: str) -> dict:
    if not path.strip():
        raise ValueError("Enter the llama-server executable path or command name.")
    config = load_config()
    config["llama_server_path"] = path.strip()
    save_config(config)
    return {"llama_server_path": config["llama_server_path"]}


# ---------- macOS native pickers ----------
# The UI has no file access of its own and the app runs as the logged-in user,
# so the folder picker is delegated to Finder via AppleScript. Output is handed
# back as POSIX paths separated by the record separator, never as user-editable
# text that could be spliced into the script.

_OSASCRIPT = "/usr/bin/osascript"
_RS = "\x1e"


def _run_osascript(script: str) -> Optional[list[str]]:
    """Return the chosen paths, or None if the user cancelled.

    A cancel exits with code 1 and "User canceled." on stderr, which is a
    normal outcome, not an error.
    """
    try:
        result = subprocess.run(
            [_OSASCRIPT, "-e", script],
            capture_output=True, text=True, timeout=300, check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("The picker timed out. Try again.")
    except OSError as e:
        raise ValueError(f"Could not open the system file dialog: {e}")

    if result.returncode != 0:
        stderr = (result.stderr or "").lower()
        if "cancel" in stderr or "(-128)" in stderr:
            return None
        raise ValueError(f"System dialog failed: {(result.stderr or '').strip()[:200]}")
    return [p for p in result.stdout.split(_RS) if p.strip()]


def choose_model_dir() -> Optional[dict]:
    """Ask Finder for a folder to use as a model directory."""
    default_dir = str(Path.home() / "Documents")
    script = (
        'set chosen to choose folder with prompt "Choose a model folder" '
        f'default location POSIX file "{default_dir}"\n'
        'return POSIX path of chosen'
    )
    paths = _run_osascript(script)
    if not paths:
        return None
    return add_model_dir(paths[0])


def choose_server_path() -> Optional[dict]:
    """Ask Finder for the llama-server executable."""
    script = (
        'set chosen to choose file with prompt "Choose the llama-server executable" '
        'default location POSIX file "/usr/local/bin"\n'
        'return POSIX path of chosen'
    )
    paths = _run_osascript(script)
    if not paths:
        return None
    executable = paths[0]
    if not os.access(executable, os.X_OK):
        raise ValueError("The selected file is not executable. Choose the llama-server binary itself, not a config or readme file.")
    return configure_server(executable)


def server_status() -> dict:
    global _process, _process_model
    with _lock:
        alive = _process is not None and _process.poll() is None
        if _process is not None and not alive:
            _close_log()
            _process = None
            _process_model = None
            pid = None
        else:
            pid = _process.pid if alive else None
        model = _process_model
    config = load_config()
    executable = config["llama_server_path"]
    return {
        "running": pid is not None,
        "model": model,
        "pid": pid,
        "llama_server_path": executable,
        "available": bool(shutil.which(executable)) or Path(executable).is_file(),
    }


def start_server(model_path: str, context_size: int = 8192, port: int = 8080) -> dict:
    global _process, _process_model, _process_log
    model = str(Path(model_path).expanduser().resolve())
    valid = {item["path"] for item in scan_models()}
    if model not in valid:
        raise ValueError("That model is not in the current scan results. Add its directory first.")
    if context_size not in (2048, 4096, 8192, 16384, 32768):
        raise ValueError("Context size must be one of 2048, 4096, 8192, 16384 or 32768.")
    if not 1024 <= int(port) <= 65535:
        raise ValueError("Port must be between 1024 and 65535.")

    config = load_config()
    executable = config["llama_server_path"]
    resolved_executable = shutil.which(executable) or (executable if Path(executable).is_file() else None)
    if not resolved_executable:
        raise ValueError("llama-server not found. Install llama.cpp or set the full llama-server path in settings.")

    with _lock:
        if _process is not None and _process.poll() is None:
            raise ValueError("A model server is already running. Stop it first.")

        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        log_file = open(LOG_PATH, "a", encoding="utf-8")
        args = [
            str(resolved_executable), "-m", model, "--host", "127.0.0.1",
            "--port", str(int(port)), "-c", str(context_size), "--metrics",
        ]
        try:
            _process = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=log_file,
                stderr=subprocess.STDOUT, start_new_session=True,
            )
        except Exception:
            log_file.close()
            raise
        _process_log = log_file
        _process_model = model
        return {"started": True, "pid": _process.pid, "model": model, "port": int(port), "log_path": str(LOG_PATH)}


def _close_log() -> None:
    global _process_log
    handle = _process_log
    _process_log = None
    if handle is not None:
        try:
            handle.close()
        except OSError:
            pass


def stop_server() -> dict:
    global _process, _process_model
    with _lock:
        process = _process
        if process is None or process.poll() is not None:
            _close_log()
            _process = None
            _process_model = None
            return {"stopped": True, "message": "No model server is currently running."}

        try:
            process.terminate()
        except OSError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
        _close_log()
        _process = None
        _process_model = None
        return {"stopped": True}


def read_log_tail(max_lines: int = 80, max_bytes: int = 200_000) -> dict:
    """Return the last `max_lines` lines without reading the whole file."""
    if not LOG_PATH.exists():
        return {"path": str(LOG_PATH), "lines": []}
    try:
        with open(LOG_PATH, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            start = max(0, size - max_bytes)
            handle.seek(start)
            data = handle.read()
    except OSError:
        return {"path": str(LOG_PATH), "lines": ["Could not read the log file."]}

    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if start > 0 and lines:
        lines = lines[1:]  # the first line is likely truncated mid-line
    return {"path": str(LOG_PATH), "lines": lines[-max_lines:]}
