# -*- coding: utf-8 -*-
"""Fetching upstream playlists with mirror fallback and last-good cache."""
from __future__ import annotations

import os
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from urllib.parse import quote

UA = "Mozilla/5.0 (Linux; Android 11; TV) AppleWebKit/537.36 tv-live-aggregator/1.0"
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


_HAVE_CURL = shutil.which("curl") is not None


def _get_curl(url: str, timeout: int) -> tuple:
    quoted = quote(url, safe=":/?#[]@!$&'()*+,;=%~.-_")
    cmd = ["curl", "-s", "-L", "--max-time", str(timeout), "-A", UA,
           "-w", "\n__HTTP__%{http_code} %{time_total}", quoted]
    p = subprocess.run(cmd, capture_output=True, timeout=timeout + 15)
    out = p.stdout
    idx = out.rfind(b"\n__HTTP__")
    if idx < 0:
        raise OSError("curl: no http trailer")
    parts = out[idx + 9:].decode(errors="ignore").split()
    code = int(parts[0]) if parts else None
    latency = int(float(parts[1]) * 1000) if len(parts) > 1 else None
    return code, out[:idx], latency


def _get(url: str, timeout: int = 30) -> tuple:
    if _HAVE_CURL:
        return _get_curl(url, timeout)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        data = r.read()
        return r.status, data, round((time.time() - t0) * 1000)


def fetch_source(source: dict, cache_dir: str | None = None, timeout: int = 30) -> dict:
    """Fetch one source. Tries url, then mirrors. Falls back to cache file.

    Returns dict(ok, text, status, latency_ms, used_url, from_cache, error).
    A failed source never raises: the pipeline skips it and reports it.
    """
    urls = [source.get("url", "")] + list(source.get("mirrors") or [])
    errors = []
    for url in urls:
        if not url:
            continue
        if url.startswith("file://"):
            path = url[len("file://"):]
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    return {"ok": True, "text": f.read(), "status": 200, "latency_ms": 0,
                            "used_url": url, "from_cache": False, "error": ""}
            except OSError as e:
                errors.append(f"{url}: {e}")
                continue
        try:
            try:
                status, data, latency = _get(url, timeout=timeout)
            except Exception:
                status, data, latency = _get(url, timeout=timeout)  # one retry
            if status == 200 and data:
                text = data.decode("utf-8", errors="ignore")
                if cache_dir:
                    os.makedirs(cache_dir, exist_ok=True)
                    cache_path = os.path.join(cache_dir, source["id"] + ".txt")
                    with open(cache_path, "w", encoding="utf-8") as f:
                        f.write(text)
                return {"ok": True, "text": text, "status": status, "latency_ms": latency,
                        "used_url": url, "from_cache": False, "error": ""}
            errors.append(f"{url}: HTTP {status}")
        except Exception as e:  # network errors are expected for some upstreams
            errors.append(f"{url}: {type(e).__name__}: {e}")
    if cache_dir:
        cache_path = os.path.join(cache_dir, source["id"] + ".txt")
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8", errors="ignore") as f:
                return {"ok": True, "text": f.read(), "status": 200, "latency_ms": None,
                        "used_url": "cache:" + cache_path, "from_cache": True,
                        "error": "; ".join(errors)}
    return {"ok": False, "text": "", "status": None, "latency_ms": None,
            "used_url": "", "from_cache": False, "error": "; ".join(errors)}
