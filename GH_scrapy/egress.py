"""按出口 IP 分桶"""

from __future__ import annotations

import socket
import threading
import time
import urllib.request

TTL = 600
_lock = threading.Lock()
_state = {"ip": None, "ts": 0.0}

_PROBES = (
    "https://api.ipify.org",
    "https://ifconfig.me/ip",
    "https://ip.sb",
)

def _fetch() -> str | None:
    for url in _PROBES:
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                ip = resp.read().decode("utf-8", "ignore").strip()
        except Exception:
            continue
        # IPv4 最长 15 位，IPv6 最长 39 位
        if ip and len(ip) <= 64 and " " not in ip:
            return ip

    return None

def _fallback() -> str:
    return f"node:{socket.gethostname()}"

def refresh(force: bool = False) -> str:
    """会阻塞"""
    now = time.time()
    with _lock:
        if not force and _state["ip"] and now - _state["ts"] < TTL:
            return _state["ip"]

    ip = _fetch()
    with _lock:
        if ip and ip != _state["ip"]:
            _state["ip"] = ip
            _state["ts"] = now

        return _state["ip"] or _fallback()

def current() -> str:
    with _lock:
        return _state["ip"] or _fallback()
