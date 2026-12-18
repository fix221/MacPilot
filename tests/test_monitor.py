"""Metric sampling: rate math, interface filtering, sysctl parsing, shapes."""

from __future__ import annotations

import time
from types import SimpleNamespace

import psutil
import pytest

from app.services import monitor


def _add_samples(*rows):
    with monitor._samples_lock:
        for row in rows:
            monitor._net_samples.append(row)


# ---------- network rate math ----------


def test_current_rates_uses_newest_sane_pair():
    _add_samples((0.0, 100, 200), (1.0, 200, 300))
    assert monitor._current_rates() == (100.0, 100.0)


def test_current_rates_ignores_duplicate_timestamps():
    _add_samples((0.0, 100, 200), (0.0, 150, 250), (1.0, 200, 300))
    assert monitor._current_rates() == (50.0, 50.0)


def test_current_rates_ignores_counter_reset():
    _add_samples((0.0, 100, 200), (1.0, 50, 150))
    assert monitor._current_rates() == (0.0, 0.0)


def test_current_rates_needs_two_samples():
    assert monitor._current_rates() == (0.0, 0.0)
    _add_samples((0.0, 100, 200))
    assert monitor._current_rates() == (0.0, 0.0)


def test_windowed_rates_averages_over_window():
    _add_samples(
        (0.0, 1000, 2000),
        (1.0, 1100, 2200),
        (2.0, 1200, 2400),
        (3.0, 1300, 2600),
    )
    assert monitor._windowed_rates(window=3.0) == (100.0, 200.0)
    assert monitor._windowed_rates(window=2.0) == (100.0, 200.0)


def test_windowed_rates_falls_back_when_span_too_short():
    _add_samples((0.0, 100, 200), (0.1, 110, 220))
    assert monitor._windowed_rates(window=3.0) == (0.0, 0.0)


# ---------- interface filtering ----------


def test_physical_counters_skip_virtual_interfaces(monkeypatch):
    counters = {
        "lo0": SimpleNamespace(bytes_sent=999, bytes_recv=999),
        "utun3": SimpleNamespace(bytes_sent=500, bytes_recv=500),
        "bridge0": SimpleNamespace(bytes_sent=400, bytes_recv=400),
        "en0": SimpleNamespace(bytes_sent=100, bytes_recv=1000),
        "en1": SimpleNamespace(bytes_sent=50, bytes_recv=500),
    }
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic=True: counters)
    assert monitor._physical_io_counters() == (150, 1500)


def test_physical_counters_survive_psutil_failure(monkeypatch):
    def boom(pernic=True):
        raise OSError("no counters")

    monkeypatch.setattr(psutil, "net_io_counters", boom)
    assert monitor._physical_io_counters() == (0, 0)


# ---------- swap ----------


def _sysctl(stdout: str):
    return lambda *args, **kwargs: SimpleNamespace(stdout=stdout, returncode=0)


def test_swap_parses_sysctl_units(monkeypatch):
    monkeypatch.setattr(
        monitor.subprocess,
        "run",
        _sysctl("total = 2048.00M  used = 123.50M  free = 1924.50M  (encrypted)"),
    )
    swap = monitor._swap_usage()

    assert swap["total"] == int(2048.00 * 1024**2)
    assert swap["used"] == int(123.50 * 1024**2)
    assert swap["free"] == int(1924.50 * 1024**2)
    assert swap["percent"] == 6.0
    assert swap["source"] == "sysctl"


def test_swap_zero_total_is_not_a_division_error(monkeypatch):
    monkeypatch.setattr(
        monitor.subprocess,
        "run",
        _sysctl("total = 0M  used = 0M  free = 0M"),
    )
    assert monitor._swap_usage()["percent"] == 0.0


def test_swap_is_cached_between_calls(monkeypatch):
    calls = {"n": 0}

    def counting_run(*args, **kwargs):
        calls["n"] += 1
        return SimpleNamespace(stdout="total = 1024.00M  used = 0M  free = 1024.00M", returncode=0)

    monkeypatch.setattr(monitor.subprocess, "run", counting_run)

    monitor._swap_usage()
    monitor._swap_usage()
    assert calls["n"] == 1

    monitor._swap_cached_at = 0.0  # force the TTL to expire
    monitor._swap_usage()
    assert calls["n"] == 2


def test_swap_falls_back_to_psutil(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("sysctl missing")

    monkeypatch.setattr(monitor.subprocess, "run", boom)
    monkeypatch.setattr(
        psutil,
        "swap_memory",
        lambda: SimpleNamespace(total=100, used=25, free=75, percent=25.0),
    )

    swap = monitor._swap_usage()
    assert swap == {"total": 100, "used": 25, "free": 75, "percent": 25.0, "source": "psutil"}


# ---------- memory pressure ----------


@pytest.mark.parametrize(
    ("level", "expected"),
    [("4", ("Critical", "high")), ("2", ("Elevated", "elevated")), ("1", ("Normal", "normal"))],
)
def test_memory_pressure_maps_sysctl_levels(monkeypatch, level, expected):
    monkeypatch.setattr(monitor.subprocess, "run", _sysctl(level + "\n"))
    assert monitor._memory_pressure() == expected


def test_memory_pressure_unknown_level_is_empty(monkeypatch):
    monkeypatch.setattr(monitor.subprocess, "run", _sysctl("not-a-number"))
    assert monitor._memory_pressure() == ("", "")


def test_usage_pressure_thresholds():
    assert monitor._usage_pressure(85) == ("High", "high")
    assert monitor._usage_pressure(70) == ("Elevated", "elevated")
    assert monitor._usage_pressure(69.9) == ("Normal", "normal")


# ---------- metrics payload ----------


def _patch_metrics_dependencies(monkeypatch):
    monkeypatch.setattr(monitor, "_ensure_sampler", lambda: None)
    monkeypatch.setattr(
        monitor, "_swap_usage",
        lambda: {"total": 100, "used": 10, "free": 90, "percent": 10.0, "source": "sysctl"},
    )
    monkeypatch.setattr(monitor, "_memory_pressure", lambda: ("Normal", "normal"))
    monkeypatch.setattr(monitor, "_current_rates", lambda: (1.0, 2.0))
    monkeypatch.setattr(monitor, "_windowed_rates", lambda: (10.0, 20.0))

    gib = 1024**3
    monkeypatch.setattr(
        psutil, "virtual_memory",
        lambda: SimpleNamespace(total=16 * gib, available=8 * gib, percent=50.0),
    )
    monkeypatch.setattr(
        psutil, "disk_usage",
        lambda path: SimpleNamespace(total=1000, used=999, free=250),
    )
    monkeypatch.setattr(psutil, "getloadavg", lambda: (1.5, 2.0, 2.5))
    monkeypatch.setattr(psutil, "pids", lambda: [1, 2, 3])
    monkeypatch.setattr(psutil, "boot_time", lambda: time.time() - 3600)
    monkeypatch.setattr(psutil, "cpu_count", lambda logical=True: 8)
    monitor._cpu_percent = 12.5


def test_metrics_uses_one_consistent_memory_formula(monkeypatch):
    _patch_metrics_dependencies(monkeypatch)
    result = monitor.metrics()

    gib = 1024**3
    assert result["memory"]["used"] == 8 * gib
    assert result["memory"]["percent"] == 50.0
    assert result["memory"]["pressure_hint"] == "Normal"
    assert result["memory"]["pressure_level"] == "normal"


def test_metrics_disk_percent_uses_total_minus_free(monkeypatch):
    _patch_metrics_dependencies(monkeypatch)
    disk = monitor.metrics()["disk"]

    assert disk["used"] == 750
    assert disk["percent"] == 75.0


def test_metrics_payload_shape(monkeypatch):
    _patch_metrics_dependencies(monkeypatch)
    result = monitor.metrics()

    assert result["cpu_percent"] == 12.5
    assert result["cpu_count"] == 8
    assert result["network"]["upload_bytes_sec"] == 10.0
    assert result["network"]["download_bytes_sec"] == 20.0
    assert result["network"]["upload_bytes_sec_instant"] == 1.0
    assert result["load_average"] == [1.5, 2.0, 2.5]
    assert result["process_count"] == 3
    assert result["uptime_seconds"] >= 3599
    assert set(result["swap"]) == {"total", "used", "free", "percent"}


def test_system_info_shape():
    info = monitor.system_info()
    for key in (
        "hostname", "mac_model", "chip_arch", "macos_version",
        "python_version", "uptime_seconds", "sampled_at",
    ):
        assert key in info
