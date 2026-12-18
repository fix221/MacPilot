"""Config loading, normalization and atomic writes."""

from __future__ import annotations

import json

import pytest

from app.services import config


def test_normalize_rejects_non_dict():
    assert config._normalize("nonsense") == config._default_config()
    assert config._normalize(None) == config._default_config()


def test_normalize_falls_back_when_model_dirs_is_not_a_list():
    data = config._normalize({"model_dirs": "~/Models", "llama_server_path": "llama-server"})
    assert data["model_dirs"] == config.DEFAULT_DIRS


def test_normalize_drops_non_string_and_empty_dirs():
    data = config._normalize({"model_dirs": ["~/A", "", None, 3, "~/B"]})
    assert data["model_dirs"] == [
        str(config.Path("~/A").expanduser()),
        str(config.Path("~/B").expanduser()),
    ]


def test_normalize_restores_default_server_path():
    for bad in ("", "   ", None, 42):
        data = config._normalize({"llama_server_path": bad})
        assert data["llama_server_path"] == "llama-server"


def test_load_config_creates_file_on_first_run():
    loaded = config.load_config()
    assert loaded["llama_server_path"] == "llama-server"
    assert config.CONFIG_PATH.exists()
    assert json.loads(config.CONFIG_PATH.read_text())["model_dirs"] == config.DEFAULT_DIRS


def test_save_and_load_round_trip():
    payload = {"model_dirs": ["/tmp/models"], "llama_server_path": "/usr/local/bin/llama-server"}
    config.save_config(payload)
    assert config.load_config() == payload


def test_save_config_leaves_no_temp_files(isolated_config):
    config.save_config({"model_dirs": ["/tmp/models"], "llama_server_path": "llama-server"})
    leftovers = [p.name for p in isolated_config.iterdir() if p.name.startswith(".config-")]
    assert leftovers == []


def test_load_config_recovers_from_corrupt_json(isolated_config):
    isolated_config.mkdir(parents=True, exist_ok=True)
    config.CONFIG_PATH.write_text("{not json", encoding="utf-8")

    loaded = config.load_config()

    assert loaded == config._default_config()
    # The corrupt file is replaced with a valid default config.
    assert json.loads(config.CONFIG_PATH.read_text())["model_dirs"] == config.DEFAULT_DIRS


def test_load_config_returns_defaults_when_unreadable(isolated_config, monkeypatch):
    # A directory where a file is expected raises OSError on read; the app must
    # keep serving defaults instead of failing every request.
    isolated_config.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "CONFIG_PATH", isolated_config)
    assert config.load_config() == config._default_config()
