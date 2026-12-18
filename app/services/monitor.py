from __future__ import annotations
import platform
import re
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
import psutil

_started = time.monotonic()

# psutil.swap_memory() reports total = used = 0 on current macOS builds, so
# read the system's own counter instead. Output looks like:
#   total = 2048.00M  used = 123.50M  free = 1924.50M  (encrypted)
_SWAP_LINE = re.compile(r"(total|used|free)\s*=\s*([0-9.]+)\s*([KMGTP])?", re.IGNORECASE)
_SWAP_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}
_SYSCTL_TTL = 5.0
_swap_cache: dict | None = None
_swap_cached_at = 0.0
_pressure_cache: tuple[str, str] | None = None
_pressure_cached_at = 0.0

# Interfaces to exclude when measuring throughput. Loopback and virtual
# bridges/tunnels inflate the counters (e.g. VM/container traffic, VPN
# encapsulation gets counted twice). We only want physical uplinks.
_VIRTUAL_PREFIXES = (
    "lo", "utun", "ipsec", "gif", "stf", "bridge", "awdl", "llw",
    "anpi", "vmenet", "ap", "p2p",
)

# Background sampler. Rates are derived from a fixed, server-side cadence so
# they never depend on how often the browser polls (which caused huge spikes
# when two requests landed milliseconds apart).
_SAMPLE_INTERVAL = 1.0          # seconds between counter snapshots
_RATE_WINDOW = 60               # keep the last 60 snapshots (≈60s)
_net_samples: deque[tuple[float, int, int]] = deque(maxlen=_RATE_WINDOW)
_samples_lock = threading.Lock()
_sampler_started = False

# CPU percentage, measured in the sampler thread. psutil keeps its
# cpu_percent(interval=None) baseline *per thread*, so calling it from the
# request thread pool would hand each worker its own arbitrary window. One
# dedicated thread reading at a fixed 1s cadence gives a stable number.
_cpu_percent = 0.0


def _physical_io_counters() -> tuple[int, int]:
    """Total bytes_sent / bytes_recv across physical network interfaces only."""
    try:
        stats = psutil.net_io_counters(pernic=True)
    except (OSError, RuntimeError):
        return 0, 0
    sent = recv = 0
    for name, counters in stats.items():
        low = name.lower()
        if any(low.startswith(p) for p in _VIRTUAL_PREFIXES):
            continue
        sent += counters.bytes_sent
        recv += counters.bytes_recv
    return sent, recv


def _record_sample(*, with_cpu: bool = True) -> None:
    global _cpu_percent
    now = time.monotonic()
    cpu = psutil.cpu_percent(interval=None) if with_cpu else None
    sent, recv = _physical_io_counters()
    with _samples_lock:
        if cpu is not None:
            _cpu_percent = cpu
        _net_samples.append((now, sent, recv))


def _sampler_loop() -> None:
    # Prime this thread's baseline; the first reading is meaningless.
    psutil.cpu_percent(interval=None)
    while True:
        time.sleep(_SAMPLE_INTERVAL)
        _record_sample()


def _ensure_sampler() -> None:
    global _sampler_started, _cpu_percent
    with _samples_lock:
        if _sampler_started:
            return
        _sampler_started = True
    # A short blocking read gives the first HTTP response a real number
    # instead of a placeholder 0%.
    _cpu_percent = psutil.cpu_percent(interval=0.1)
    _record_sample(with_cpu=False)
    threading.Thread(target=_sampler_loop, name="net-sampler", daemon=True).start()


def _current_rates() -> tuple[float, float]:
    """Upload / download bytes-per-second over the most recent stable window.

    Uses the two newest snapshots but only if their time delta is a sane
    sampling gap; falls back to the newest pair that is at least ~0.5s apart.
    """
    with _samples_lock:
        samples = list(_net_samples)
    if len(samples) < 2:
        return 0.0, 0.0
    # Walk back until we find a pair separated by a sane interval (counter
    # resets or duplicate timestamps produce non-positive deltas).
    idx = len(samples) - 1
    while idx > 0:
        t1, tx1, rx1 = samples[idx - 1]
        t2, tx2, rx2 = samples[idx]
        dt = t2 - t1
        if dt >= 0.5 and tx2 >= tx1 and rx2 >= rx1:
            return (tx2 - tx1) / dt, (rx2 - rx1) / dt
        idx -= 1
    return 0.0, 0.0


def _windowed_rates(window: float = 3.0) -> tuple[float, float]:
    """Average rate over roughly `window` seconds ending at the newest sample.

    Smooths short-lived spikes/dips so the chart reads steadily, while the
    underlying counters stay exact. Falls back to zero if no usable span exists.
    """
    with _samples_lock:
        samples = list(_net_samples)
    if len(samples) < 2:
        return 0.0, 0.0
    t_end, tx_end, rx_end = samples[-1]
    # Find the oldest sample that is still within the window (at least ~1s back).
    t_start, tx_start, rx_start = samples[0]
    for t, tx, rx in samples:
        if t_end - t >= window:
            t_start, tx_start, rx_start = t, tx, rx
        else:
            break
    dt = t_end - t_start
    if dt < 0.5 or tx_end < tx_start or rx_end < rx_start:
        # Not enough history yet; fall back to instantaneous pair.
        return _current_rates()
    return (tx_end - tx_start) / dt, (rx_end - rx_start) / dt


def _swap_usage() -> dict:
    """Current swap file usage, cached, with psutil as a fallback.

    macOS allocates swap lazily: `total = 0` simply means no swap file is in
    use yet, which is normal on a healthy machine.
    """
    global _swap_cache, _swap_cached_at

    now = time.monotonic()
    cached = _swap_cache
    if cached is not None and now - _swap_cached_at < _SYSCTL_TTL:
        return cached

    result = None
    try:
        out = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "vm.swapusage"],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout
        values: dict[str, int] = {}
        for key, number, unit in _SWAP_LINE.findall(out):
            values[key.lower()] = int(float(number) * _SWAP_UNITS[unit.upper()])
        if "total" in values and "used" in values:
            total, used = values["total"], values["used"]
            result = {
                "total": total,
                "used": used,
                "free": values.get("free", max(0, total - used)),
                "percent": round(used / total * 100, 1) if total else 0.0,
                "source": "sysctl",
            }
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        result = None

    if result is None:
        swap = psutil.swap_memory()
        result = {
            "total": swap.total,
            "used": swap.used,
            "free": swap.free,
            "percent": round(swap.percent, 1),
            "source": "psutil",
        }

    _swap_cache = result
    _swap_cached_at = now
    return result


def _memory_pressure() -> tuple[str, str]:
    """macOS's own pressure level: (label, css level).

    `kern.memorystatus_vm_pressure_level` is what the system uses to decide
    about compressing and swapping: 1 normal, 2 warning, 4 critical. Falls back
    to a usage-percentage guess only when the sysctl is unavailable.
    """
    global _pressure_cache, _pressure_cached_at

    now = time.monotonic()
    if _pressure_cache is not None and now - _pressure_cached_at < _SYSCTL_TTL:
        return _pressure_cache

    result = None
    try:
        out = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout.strip()
        level = int(out)
        if level >= 4:
            result = ("Critical", "high")
        elif level >= 2:
            result = ("Elevated", "elevated")
        elif level >= 1:
            result = ("Normal", "normal")
    except (OSError, subprocess.SubprocessError, ValueError):
        result = None

    if result is not None:
        _pressure_cache = result
        _pressure_cached_at = now
    return result if result is not None else ("", "")


def _usage_pressure(percent: float) -> tuple[str, str]:
    if percent >= 85:
        return ("High", "high")
    if percent >= 70:
        return ("Elevated", "elevated")
    return ("Normal", "normal")


def _mac_model() -> str:
    try:
        out = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "hw.model"],
            capture_output=True, text=True, timeout=2, check=False
        )
        return out.stdout.strip() or platform.machine()
    except Exception:
        return platform.machine()

def system_info() -> dict:
    return {
        "hostname": platform.node(),
        "mac_model": _mac_model(),
        "chip_arch": platform.machine(),
        "macos_version": platform.mac_ver()[0] or platform.platform(),
        "python_version": platform.python_version(),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
        "sampled_at": datetime.now(timezone.utc).isoformat(),
    }

def metrics() -> dict:
    _ensure_sampler()
    vm = psutil.virtual_memory()
    swap = _swap_usage()
    # psutil's macOS `used` is just active + wired, so it leaves out compressed
    # memory (several GB on a busy machine) and contradicts its own `percent`,
    # which is computed from total - available. Use one formula for both so the
    # percentage and the "used / total" line always agree.
    mem_used = max(0, vm.total - vm.available)
    mem_percent = round(mem_used / vm.total * 100, 1) if vm.total else 0.0
    pressure_label, pressure_level = _memory_pressure()
    if not pressure_label:
        pressure_label, pressure_level = _usage_pressure(mem_percent)
    # macOS APFS shares one container across volumes; psutil's "used" on "/"
    # only reflects the tiny read-only system volume, so it reads far too low.
    # Use total - free, which matches the space actually occupied (Finder /
    # "About This Mac" behaviour).
    disk = psutil.disk_usage("/")
    disk_used = max(0, disk.total - disk.free)
    disk_percent = round(disk_used / disk.total * 100, 1) if disk.total else 0.0
    tx_inst, rx_inst = _current_rates()
    tx_rate, rx_rate = _windowed_rates()
    with _samples_lock:
        cpu_percent = _cpu_percent
    try:
        load = list(psutil.getloadavg())
    except (AttributeError, OSError):
        load = []
    return {
        "cpu_percent": cpu_percent,
        "cpu_count": psutil.cpu_count(logical=True) or 0,
        "memory": {
            "total": vm.total,
            "used": mem_used,
            "available": vm.available,
            "percent": mem_percent,
            "pressure_hint": pressure_label,
            "pressure_level": pressure_level,
        },
        "swap": {
            "total": swap["total"], "used": swap["used"],
            "free": swap["free"], "percent": swap["percent"],
        },
        "disk": {"total": disk.total, "used": disk_used, "free": disk.free, "percent": disk_percent},
        "network": {
            "upload_bytes_sec": tx_rate,
            "download_bytes_sec": rx_rate,
            "upload_bytes_sec_instant": tx_inst,
            "download_bytes_sec_instant": rx_inst,
        },
        "load_average": load,
        "process_count": len(psutil.pids()),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
    }
