from __future__ import annotations
import asyncio
import os
import platform
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .services.monitor import metrics, system_info
from .services.config import load_config
from .services import models as model_service

ROOT = Path(__file__).resolve().parent

# Every endpoint here is unauthenticated and can start a local process, so it
# must never be reachable from the LAN. Uvicorn defaults to 127.0.0.1; this
# guard covers someone passing --host 0.0.0.0 by hand.
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _requested_host() -> Optional[str]:
    argv = sys.argv
    for index, arg in enumerate(argv):
        if arg == "--host" and index + 1 < len(argv):
            return argv[index + 1]
        if arg.startswith("--host="):
            return arg.split("=", 1)[1]
    return None


def _assert_local_bind() -> None:
    host = _requested_host()
    if host is None or host in _LOCAL_HOSTS:
        return
    if os.environ.get("MACPILOT_ALLOW_REMOTE") == "1":
        print(
            f"Warning: MacPilot is listening on {host} with no authentication. "
            "Only do this if you understand the risk.",
            file=sys.stderr,
        )
        return
    raise RuntimeError(
        f"Refusing to start: MacPilot can only bind to localhost; --host is {host}. "
        "The server has no authentication, so exposing it to the LAN lets anyone run diagnostics or start local processes. "
        "Set MACPILOT_ALLOW_REMOTE=1 to override."
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _assert_local_bind()
    try:
        yield
    finally:
        # The model server runs in its own session, so Ctrl+C would otherwise
        # leave llama-server holding the port after MacPilot exits.
        await asyncio.to_thread(model_service.stop_server)


app = FastAPI(title="MacPilot", version="0.1.0", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

class AddDirRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)

class ConfigureServerRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)

class StartModelRequest(BaseModel):
    model_path: str = Field(min_length=1, max_length=2000)
    context_size: int = 8192
    port: int = 8080

class DiagnosticRequest(BaseModel):
    host: str = Field(min_length=1, max_length=253)

@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")

@app.get("/api/info")
def api_info():
    return system_info()

@app.get("/api/metrics")
def api_metrics():
    return metrics()

@app.get("/api/config")
def api_config():
    config = load_config()
    return {"model_dirs": config["model_dirs"], "llama_server_path": config["llama_server_path"]}

@app.get("/api/models")
def api_models():
    return {"models": model_service.scan_models()}

@app.post("/api/model-dirs")
def api_add_model_dir(body: AddDirRequest):
    try:
        return model_service.add_model_dir(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.delete("/api/model-dirs")
def api_remove_model_dir(body: AddDirRequest):
    try:
        return model_service.remove_model_dir(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/model-dirs/pick")
def api_pick_model_dir():
    """Open the macOS folder picker and add whatever the user chooses."""
    try:
        result = model_service.choose_model_dir()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if result is None:
        return {"cancelled": True}
    return {"cancelled": False, **result}

@app.post("/api/llama-server-path/pick")
def api_pick_server_path():
    """Open the macOS file picker for the llama-server executable."""
    try:
        result = model_service.choose_server_path()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if result is None:
        return {"cancelled": True}
    return {"cancelled": False, **result}

@app.post("/api/llama-server-path")
def api_configure_server(body: ConfigureServerRequest):
    return model_service.configure_server(body.path)

@app.get("/api/llama-server/status")
def api_server_status():
    return model_service.server_status()

@app.post("/api/llama-server/start")
def api_server_start(body: StartModelRequest):
    try:
        return model_service.start_server(body.model_path, body.context_size, body.port)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Failed to start: {e}")

@app.post("/api/llama-server/stop")
def api_server_stop():
    return model_service.stop_server()

@app.get("/api/llama-server/log")
def api_server_log():
    return model_service.read_log_tail()

@app.post("/api/network/dns")
def api_dns(body: DiagnosticRequest):
    host = body.host.strip().rstrip(".")
    if not host or any(c.isspace() for c in host) or "/" in host or "\\" in host:
        raise HTTPException(status_code=400, detail="Enter a valid hostname or IP address.")
    try:
        results = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addresses = sorted({item[4][0] for item in results})
        return {"host": host, "addresses": addresses}
    except socket.gaierror as e:
        raise HTTPException(status_code=400, detail=f"DNS lookup failed: {e}")

@app.post("/api/network/ping")
def api_ping(body: DiagnosticRequest):
    host = body.host.strip()
    if not host or any(c.isspace() for c in host) or host.startswith("-") or "/" in host:
        raise HTTPException(status_code=400, detail="Enter a valid hostname or IP address.")
    try:
        result = subprocess.run(
            ["/sbin/ping", "-c", "4", "-W", "1500", host],
            capture_output=True, text=True, timeout=9, check=False
        )
        output = (result.stdout + "\n" + result.stderr).strip()
        return {"host": host, "return_code": result.returncode, "output": output[-6000:]}
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=408, detail="Ping timed out.")
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Could not run ping: {e}")

@app.get("/api/health")
def api_health():
    return {"ok": True, "platform": platform.platform()}
