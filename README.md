# MacPilot

English | [Chinese](README_CN.md)

A local-only macOS system dashboard and operations console. Python + FastAPI on the backend, plain HTML/CSS/JS on the frontend, with Chart.js and fonts bundled locally. The server binds to `127.0.0.1` only, makes no external network requests, and runs entirely as a normal user.

It combines three things in one small app: live system telemetry (CPU, memory, swap, disk, network throughput), a local LLM model manager (scan `.gguf` files, launch and stop `llama-server`), and basic network diagnostics (DNS and ping). The whole project is about 3,400 lines of source with three runtime dependencies (`fastapi`, `uvicorn`, `psutil`) and an 83-test suite.

<img src="docs/screenshot.png" width="720" alt="MacPilot dashboard showing CPU, memory, disk, swap and live charts">

## Features

**Dashboard**
- Live CPU, memory, swap and disk usage, refreshed every 2 seconds
- Memory pressure badge driven by macOS's own `kern.memorystatus_vm_pressure_level`
- Network throughput charted over the last 60 samples
- Uptime, load average, process count and device model / macOS version

**AI Lab**
- Scan user-selected folders for `.gguf` models
- Start and stop a local `llama-server` process with a chosen context size and port
- Read the server's log tail without leaving the page

**Network diagnostics**
- DNS lookup for a hostname or IP address
- Ping test (4 ICMP packets)

**Interface**
- The UI defaults to English, with a Chinese toggle in the top bar that remembers the choice
- Static labels, dynamic toasts, confirmations and known backend error messages are all translated when Chinese is selected

**Privacy and footprint**
- Listens on `127.0.0.1` only and refuses to start on any other host
- Fonts and the chart library are bundled locally, so the page never phones home
- Runs as a normal user; no `sudo`, no SIP changes, no system file edits

## Design notes

- **Fixed-cadence sampler.** Network rates come from a 1 Hz background thread with a 60-sample ring buffer, not from client requests. Rates are therefore stable regardless of browser polling, and `psutil.cpu_percent` is read from one dedicated thread so its per-thread baseline stays consistent.
- **macOS-specific measurements.** Swap is parsed from `sysctl vm.swapusage` (psutil returns zeros on current macOS), memory pressure comes from `kern.memorystatus_vm_pressure_level`, disk usage is `total - free` to match APFS container semantics, and virtual interfaces (`lo`, `utun`, `bridge`, …) are excluded from throughput counters.
- **Local-first hardening.** The process refuses to bind a non-loopback host unless explicitly overridden, model directory scans reject system/broad paths (`/`, `/Volumes`, `~/Library`, …), config writes are atomic (`mkstemp` + `fsync` + `os.replace`), and any `llama-server` child process is terminated when MacPilot exits.
- **No frontend dependencies to install.** Chart.js and the variable fonts are vendored under `app/static/vendor/`, so the page renders offline and makes no third-party requests.

## Requirements

- macOS on Apple Silicon or Intel
- Python 3.10 or newer (`python3 --version`)
- Internet access only for installing the Python packages

## Quick start

1. Download or clone this folder.
2. Double-click `start.command` in Finder.
3. Open <http://127.0.0.1:8765>.

The script creates `.venv` if needed, checks the Python version, installs dependencies, verifies the app imports, and then starts the server.

## Manual setup

```bash
cd ~/Downloads/MacPilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Notes:
- If you use `uv`, `uv venv --python 3.12 .venv` also works. uv environments have no `pip`, so install with `uv pip install -r requirements.txt`.
- If an existing `.venv` was built with an older Python, delete it with `rm -rf .venv` before rerunning `start.command`.

## Configuration

- Config file: `~/Library/Application Support/MacPilot/config.json`
- Default model folders: `~/Documents/Models`, `~/Downloads`, `~/Models`
- Settings stored: `model_dirs`, `llama_server_path`
- Writes are atomic, so an interrupted save cannot corrupt the file

## Model scanning

- Use "Browse…" to pick a folder in the native macOS dialog, or type a path and press "Add".
- Each folder in the list has a "×" button to remove it. Removing a folder never deletes files; at least one folder must remain.
- Results are cached for 10 seconds; adding or removing a folder invalidates the cache immediately.
- `.git`, `node_modules`, `.Trash`, `.venv` and similar folders are skipped.
- Other hidden folders are still scanned, so LM Studio's `~/.cache/lm-studio/models` works.
- Symlinked model folders are followed, with inode tracking to prevent loops.
- Rejected targets: `/`, `/Volumes`, `$HOME`, `~/Library`, `~/.Trash`, and system directories. Pick a specific folder such as `/Volumes/External/Models` instead.

## llama-server

- Works when `llama-server` is on `PATH`, or when you pick the executable with "Browse…" or enter its full path in AI Lab.
- The process is launched as the current user, bound to `127.0.0.1`.
- When MacPilot exits, a server it started is stopped and its port released.
- Logs are written to `~/Library/Application Support/MacPilot/llama-server.log`.

## Troubleshooting

- **Page cannot be reached**: keep the Terminal window open and read the error above the `MacPilot is starting:` line.
- **`MacPilot requires Python 3.10 or newer`**: install a newer Python (`brew install python@3.12`) and delete the old `.venv`.
- **Swap shows `Unused`**: macOS allocates swap lazily. A total of 0 means no swap file exists, which is normal on a healthy machine. MacPilot reads `sysctl vm.swapusage`, matching Activity Monitor.
- **Memory used differs from `top`**: `top` counts inactive and cached pages as used. MacPilot follows Activity Monitor and treats them as available, so it also counts compressed memory. The percentage and the "used / total" line use the same formula.
- **High memory usage but the badge says `Normal`**: the badge reports the system's real pressure level, not the usage percentage. macOS keeps pressure normal for a long time by compressing memory, so the two can legitimately disagree.
- **llama-server not found**: install llama.cpp (`brew install llama.cpp`) or set the full executable path in AI Lab.
- **Model list is empty**: confirm the folder actually contains `.gguf` files and is listed under "Model directories".

## Security notes

- Keep the server bound to `127.0.0.1`; do not port-forward port 8765.
- MacPilot refuses to start with a non-local `--host`. `MACPILOT_ALLOW_REMOTE=1` overrides this, and you should not need it.
- Every endpoint is unauthenticated by design, because it is meant for one local user.
- The UI cannot execute arbitrary shell commands. AI Lab only runs the configured `llama-server` executable with a scanned model path.

## Stopping

Press `Ctrl+C` in Terminal. Any model server started by MacPilot is shut down automatically.

## Development

Install the test dependencies into the existing virtualenv and run the suite:

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest
```

The 83 tests cover config normalization and atomic writes, network rate math, sysctl parsing, interface filtering, metric payload shapes, GGUF scanning and symlink-loop protection, directory guards, llama-server validation, log tailing, and the HTTP API contract. Each test runs with its config directory redirected to a temporary folder and module caches reset, so the suite never reads or writes `~/Library/Application Support/MacPilot` and does not need network access. Endpoints that would open native macOS dialogs are intentionally not exercised.

To run the app during development, use `./start.command` or:

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

## Project layout

- `start.command` — launcher: version check, venv, dependencies, preflight
- `requirements.txt` — FastAPI, Uvicorn, psutil
- `requirements-dev.txt` — pytest, httpx (test client only)
- `pytest.ini` — pytest configuration
- `app/main.py` — FastAPI app, routes, local-only guard, shutdown hook
- `app/services/config.py` — atomic, lock-protected config handling
- `app/services/monitor.py` — CPU / memory / swap / disk / network sampling
- `app/services/models.py` — GGUF scanning and llama-server lifecycle
- `app/static/index.html` — single-page UI
- `app/static/style.css` — design tokens and layout
- `app/static/app.js` — routing, polling, chart rendering
- `app/static/i18n.js` — English / Chinese string table, language toggle and error localization
- `app/static/fonts.css` — self-hosted `@font-face` rules
- `app/static/vendor/` — Chart.js and bundled fonts (OFL 1.1)
- `tests/` — pytest suite (config, monitor, models, API)
- `docs/screenshot.png` — dashboard screenshot used above (English UI)
- `docs/screenshot.zh-CN.png` — same dashboard in the Chinese UI
- `README_CN.md` — Chinese README
