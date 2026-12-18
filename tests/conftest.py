"""Shared fixtures.

Every test runs with the config directory redirected into a temporary folder so
no test can read or write the real
``~/Library/Application Support/MacPilot/config.json``.
"""

from __future__ import annotations

import pytest

from app.services import config as config_module
from app.services import models as models_module
from app.services import monitor as monitor_module


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    app_dir = tmp_path / "MacPilot"
    monkeypatch.setattr(config_module, "APP_DIR", app_dir)
    monkeypatch.setattr(config_module, "CONFIG_PATH", app_dir / "config.json")
    yield app_dir


@pytest.fixture(autouse=True)
def reset_monitor_state():
    """Clear the module-level caches and sample buffer between tests."""
    monitor_module._swap_cache = None
    monitor_module._swap_cached_at = 0.0
    monitor_module._pressure_cache = None
    monitor_module._pressure_cached_at = 0.0
    monitor_module._cpu_percent = 0.0
    with monitor_module._samples_lock:
        monitor_module._net_samples.clear()
    yield


@pytest.fixture(autouse=True)
def reset_model_state():
    """Clear scan cache and any tracked process so tests never share state."""
    models_module._scan_cache = []
    models_module._scan_cached_at = 0.0
    models_module._process = None
    models_module._process_model = None
    models_module._process_log = None
    yield
