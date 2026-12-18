"""Model scanning, directory guards, and llama-server lifecycle validation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services import config
from app.services import models


# ---------- path guards ----------


@pytest.mark.parametrize(
    "path",
    [
        Path("/"),
        Path("/Volumes"),
        Path.home(),
        Path.home() / "Library",
        Path.home() / "Library" / "Application Support",
        Path.home() / ".Trash",
        Path("/System"),
        Path("/System/Library"),
        Path("/usr/local"),
        Path("/Applications"),
        Path("/private/tmp"),
    ],
)
def test_is_forbidden_blocks_broad_and_system_paths(path):
    assert models._is_forbidden(path) is True


@pytest.mark.parametrize(
    "path",
    [Path("/Volumes/External/Models"), Path("/Users/someone/Models"), Path("/opt/llama/models")],
)
def test_is_forbidden_allows_specific_user_paths(path):
    assert models._is_forbidden(path) is False


# ---------- .gguf scanning ----------


def test_iter_gguf_finds_models_and_skips_noise(tmp_path):
    (tmp_path / "a.gguf").write_bytes(b"x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "b.gguf").write_bytes(b"x")
    (sub / "notes.txt").write_text("ignore")
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "c.gguf").write_bytes(b"x")
    git = tmp_path / ".git"
    git.mkdir()
    (git / "d.gguf").write_bytes(b"x")
    (tmp_path / "UPPER.GGUF").write_bytes(b"x")

    found = {Path(p).name for p in models._iter_gguf(tmp_path)}
    assert found == {"a.gguf", "b.gguf", "UPPER.GGUF"}


def test_iter_gguf_follows_symlinked_models_but_survives_loops(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "linked.gguf").write_bytes(b"x")
    root = tmp_path / "root"
    root.mkdir()
    os.symlink(real, root / "link")
    os.symlink(root, root / "loop")  # symlink back to its own ancestor

    found = [Path(p).name for p in models._iter_gguf(root)]
    assert found == ["linked.gguf"]


# ---------- model directory management ----------


def test_add_model_dir_rejects_relative_path():
    with pytest.raises(ValueError, match="absolute path"):
        models.add_model_dir("Models")


def test_add_model_dir_rejects_missing_directory(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        models.add_model_dir(str(tmp_path / "nope"))


def test_add_model_dir_rejects_forbidden_path():
    with pytest.raises(ValueError, match="too broad|system folder"):
        models.add_model_dir("/")


def test_add_and_remove_model_dir_round_trip(tmp_path, monkeypatch):
    # tmp_path lives under /private/var, which the real guard blocks on purpose;
    # the guard itself is covered by test_is_forbidden_*. Here we only exercise
    # the add/remove bookkeeping.
    monkeypatch.setattr(models, "_is_forbidden", lambda path: False)
    target = tmp_path / "Models"
    target.mkdir()

    added = models.add_model_dir(str(target))["model_dirs"]
    assert str(target.resolve()) in added

    # Adding again is a no-op, not a duplicate.
    again = models.add_model_dir(str(target))["model_dirs"]
    assert again.count(str(target.resolve())) == 1

    removed = models.remove_model_dir(str(target))["model_dirs"]
    assert str(target.resolve()) not in removed


def test_remove_model_dir_rejects_unknown_path(tmp_path):
    with pytest.raises(ValueError, match="not in the current list"):
        models.remove_model_dir(str(tmp_path / "not-listed"))


def test_remove_model_dir_requires_at_least_one_remaining(tmp_path):
    target = tmp_path / "Only"
    target.mkdir()
    config.save_config({"model_dirs": [str(target.resolve())], "llama_server_path": "llama-server"})

    with pytest.raises(ValueError, match="At least one model directory"):
        models.remove_model_dir(str(target))


def test_configure_server_persists_path():
    saved = models.configure_server("/opt/llama/llama-server")
    assert saved["llama_server_path"] == "/opt/llama/llama-server"
    assert config.load_config()["llama_server_path"] == "/opt/llama/llama-server"


def test_configure_server_rejects_blank_path():
    with pytest.raises(ValueError):
        models.configure_server("   ")


# ---------- scan cache ----------


def test_scan_models_cache_and_force_refresh(monkeypatch):
    calls = {"n": 0}

    def fake_collect():
        calls["n"] += 1
        return [{"name": "m.gguf", "path": "/m/m.gguf", "size_bytes": 1}]

    monkeypatch.setattr(models, "_collect_models", fake_collect)

    assert models.scan_models() is not None
    models.scan_models()
    assert calls["n"] == 1

    models.scan_models(force=True)
    assert calls["n"] == 2

    models._invalidate_scan_cache()
    models.scan_models()
    assert calls["n"] == 3


# ---------- llama-server ----------


def test_server_status_when_not_running():
    status = models.server_status()
    assert status["running"] is False
    assert status["pid"] is None
    assert status["model"] is None
    assert "available" in status


def test_stop_server_without_process_is_safe():
    assert models.stop_server()["stopped"] is True


def _model_file(tmp_path):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"gguf")
    return model, str(model.resolve())


def test_start_server_rejects_unscanned_model(monkeypatch, tmp_path):
    model, _ = _model_file(tmp_path)
    monkeypatch.setattr(models, "scan_models", lambda: [])

    with pytest.raises(ValueError, match="not in the current scan results"):
        models.start_server(str(model))


def test_start_server_rejects_invalid_context_size(monkeypatch, tmp_path):
    model, resolved = _model_file(tmp_path)
    monkeypatch.setattr(models, "scan_models", lambda: [{"path": resolved}])

    with pytest.raises(ValueError, match="Context size"):
        models.start_server(str(model), context_size=1234)


def test_start_server_rejects_invalid_port(monkeypatch, tmp_path):
    model, resolved = _model_file(tmp_path)
    monkeypatch.setattr(models, "scan_models", lambda: [{"path": resolved}])

    with pytest.raises(ValueError, match="Port"):
        models.start_server(str(model), context_size=8192, port=80)


# ---------- log tail ----------


def test_read_log_tail_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "LOG_PATH", tmp_path / "missing.log")
    assert models.read_log_tail()["lines"] == []


def test_read_log_tail_returns_last_lines(tmp_path, monkeypatch):
    log = tmp_path / "server.log"
    log.write_text("".join(f"line {i}\n" for i in range(100)), encoding="utf-8")
    monkeypatch.setattr(models, "LOG_PATH", log)

    result = models.read_log_tail(max_lines=5)
    assert result["lines"] == [f"line {i}" for i in range(95, 100)]


def test_read_log_tail_drops_truncated_first_line(tmp_path, monkeypatch):
    log = tmp_path / "server.log"
    log.write_text("".join(f"key{i}\n" for i in range(1001)), encoding="utf-8")
    monkeypatch.setattr(models, "LOG_PATH", log)

    lines = models.read_log_tail(max_lines=3, max_bytes=40)["lines"]
    assert lines == ["key998", "key999", "key1000"]
