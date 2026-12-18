# -*- coding: utf-8 -*-
"""Stream probing: verify a line actually plays (manifest + first segment).

Statuses:
  verified     manifest 200 and first TS/MP4 segment readable
  manifest_ok  manifest 200 with segments listed, segment check inconclusive
  dead         HTTP 404/410, or 200 but body is not a stream (HTML etc.)
               (403 is unknown: geo/IP/auth binding can differ per network)
  unknown      timeout / TLS / network error, or non-HTTP protocol
               (rtmp/mitv/rtp may still play on a TV; kept, sorted last)

Uses curl when available (its TLS stack reaches some CDNs that Python's
does not), otherwise urllib. Both paths share the same verdict logic.
"""
from __future__ import annotations

import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urljoin

from .models import PROTOCOL_RANK, protocol_of

UA = "Mozilla/5.0 (Linux; Android 11; TV) AppleWebKit/537.36 VLC/3.0"
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE
_HAVE_CURL = shutil.which("curl") is not None


def _quote(url: str) -> str:
    return quote(url, safe=":/?#[]@!$&'()*+,;=%~.-_")


def _fetch_curl(url: str, timeout: int, max_bytes: int = 200_000, range_head: bool = False):
    # Probing must use the direct domestic vantage: never route through the
    # local proxy env (http_proxy) inherited from scan_and_push.py. Routing
    # probes via the CF Worker nodes both burns the Workers daily quota
    # (~30k requests per scan) and corrupts verdicts with a foreign exit IP.
    cmd = ["curl", "-s", "-L", "--noproxy", "*", "--max-time", str(timeout), "-A", UA,
           "-w", "\n__HTTP__%{http_code} %{time_total}"]
    if range_head:
        cmd += ["--range", "0-65535"]
    cmd.append(_quote(url))
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    except Exception as e:
        return None, b"", None, str(e)[:100]
    out = p.stdout
    idx = out.rfind(b"\n__HTTP__")
    if idx < 0:
        return None, out[:max_bytes], None, "no http trailer"
    body = out[:idx]
    parts = out[idx + 9:].decode(errors="ignore").split()
    code = int(parts[0]) if parts else None
    latency = int(float(parts[1]) * 1000) if len(parts) > 1 else None
    return code, body[:max_bytes], latency, ""


def _fetch_urllib(url: str, timeout: int, max_bytes: int = 200_000, range_head: bool = False):
    headers = {"User-Agent": UA, "Accept": "*/*"}
    if range_head:
        headers["Range"] = "bytes=0-65535"
    req = urllib.request.Request(_quote(url), headers=headers)
    t0 = time.time()
    # Direct connection only (see _fetch_curl): ignore env proxies.
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=_ctx))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read(max_bytes), int((time.time() - t0) * 1000), ""
    except urllib.error.HTTPError as e:
        return e.code, b"", int((time.time() - t0) * 1000), str(e)
    except Exception as e:
        return None, b"", int((time.time() - t0) * 1000), f"{type(e).__name__}: {e}"[:120]


def _fetch(url: str, timeout: int, max_bytes: int = 200_000, range_head: bool = False):
    if _HAVE_CURL:
        return _fetch_curl(url, timeout, max_bytes, range_head)
    return _fetch_urllib(url, timeout, max_bytes, range_head)


def _segments(manifest_text: str):
    return [l.strip() for l in manifest_text.splitlines() if l.strip() and not l.startswith("#")]


def probe_line(url: str, timeout: int = 7) -> dict:
    if not url.startswith("http"):
        return {"status": "unknown", "latency_ms": None, "kind": "non-http"}
    code, data, latency, err = _fetch(url, timeout)
    if code == 403:
        return {"status": "unknown", "latency_ms": latency, "kind": "http-403"}
    if code in (404, 410):
        return {"status": "dead", "latency_ms": latency, "kind": f"http-{code}"}
    if code != 200:
        return {"status": "unknown", "latency_ms": latency, "kind": err or f"http-{code}"}
    if data and data[0] == 0x47:
        return {"status": "verified", "latency_ms": latency, "kind": "ts-direct"}
    if b"ftyp" in data[:64]:
        return {"status": "verified", "latency_ms": latency, "kind": "mp4"}
    if b"#EXTM3U" in data or b"#EXT-X-" in data:
        segs = _segments(data.decode("utf-8", errors="ignore"))
        if not segs:
            return {"status": "manifest_ok", "latency_ms": latency, "kind": "m3u8-master"}
        seg = urljoin(url, segs[0])
        if ".m3u8" in seg:
            code2, data2, _, err2 = _fetch(seg, timeout)
            if code2 != 200:
                return {"status": "unknown", "latency_ms": latency, "kind": "variant-" + (err2 or str(code2))}
            segs2 = _segments(data2.decode("utf-8", errors="ignore"))
            if not segs2:
                return {"status": "manifest_ok", "latency_ms": latency, "kind": "m3u8-variant"}
            seg = urljoin(seg, segs2[0])
        code3, body, _, _ = _fetch(seg, timeout, max_bytes=65536, range_head=True)
        seg_ok = code3 in (200, 206) and len(body) > 1024 and (
            body[0] == 0x47 or b"ftyp" in body[:64] or len(body) > 8192)
        if seg_ok:
            return {"status": "verified", "latency_ms": latency, "kind": "m3u8"}
        if code3 == 403:
            return {"status": "manifest_ok", "latency_ms": latency, "kind": "segment-403"}
        if code3 in (404, 410):
            return {"status": "dead", "latency_ms": latency, "kind": f"segment-{code3}"}
        return {"status": "manifest_ok", "latency_ms": latency, "kind": "m3u8-seg-unconfirmed"}
    return {"status": "dead", "latency_ms": latency, "kind": f"not-stream-{len(data)}B"}


def probe_lines(lines: list, cap: int = 0, timeout: int = 7, workers: int = 32,
                priority_categories: tuple = ("cctv", "satellite")) -> dict:
    """Probe lines in place (sets line['probe']). Returns stats.

    Lines are ordered so core categories are probed first; `cap` limits how
    many lines get probed (0 = all). Unprobed lines keep status 'skipped'.
    Identical URLs are probed once.
    """
    # order: core categories first (caller passes lines with _cat hint if set)
    ordered = sorted(lines, key=lambda l: (0 if l.get("_cat") in priority_categories else 1,
                                           l.get("priority", 999)))
    seen = {}
    todo = []
    for line in ordered:
        if line["url"] in seen:
            continue
        seen[line["url"]] = line
        todo.append(line)
    if cap and cap > 0:
        todo = todo[:cap]
    results = {}
    if todo:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(probe_line, l["url"], timeout): l for l in todo}
            for fut in as_completed(futs):
                line = futs[fut]
                results[line["url"]] = fut.result()
    for line in lines:
        if line["url"] in results:
            line["probe"] = results[line["url"]]
    stats = {"probed": len(todo), "unique_urls": len(seen)}
    for status in ("verified", "manifest_ok", "dead", "unknown"):
        stats[status] = sum(1 for r in results.values() if r["status"] == status)
    return stats


CORE_CATEGORIES = ("cctv", "satellite")


def probe_channels(channels: list, timeout: int = 7, workers: int = 32,
                   target: int = 3, max_total: int = 30000) -> dict:
    """Probe per channel with early stop.

    For each channel, probe its lines in priority order until ``target``
    lines pass (verified/manifest_ok) or its lines run out, so the
    probed (live) playlist covers every channel that has any playable
    line without probing every duplicate. Identical URLs across
    channels are probed once. Unprobed lines get status 'skipped'.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    cache = {}
    cache_lock = threading.Lock()
    counter = {"n": 0}
    counter_lock = threading.Lock()
    host_sems = {}
    host_lock = threading.Lock()

    def host_sem(url):
        from urllib.parse import urlparse
        host = urlparse(url).netloc.lower()
        with host_lock:
            if host not in host_sems:
                host_sems[host] = threading.Semaphore(6)
            return host_sems[host]

    def probe_cached(url):
        with cache_lock:
            if url in cache:
                return cache[url]
        with counter_lock:
            if counter["n"] >= max_total:
                return {"status": "skipped", "latency_ms": None, "kind": "probe-cap"}
            counter["n"] += 1
        with host_sem(url):  # be polite per host; avoids self-inflicted 403s
            result = probe_line(url, timeout=timeout)
        with cache_lock:
            cache[url] = result
        return result

    def channel_task(ch):
        ordered = sorted(ch["lines"], key=lambda l: (l.get("priority", 999),
                                                     PROTOCOL_RANK.get(protocol_of(l["url"]), 5)))
        passed = 0
        for line in ordered:
            if passed >= target:
                line["probe"] = {"status": "skipped", "latency_ms": None,
                                 "kind": "early-stop"}
                continue
            result = probe_cached(line["url"])
            line["probe"] = dict(result)
            if result["status"] in ("verified", "manifest_ok"):
                passed += 1

    core = sorted((c for c in channels if c.get("category") in CORE_CATEGORIES),
                  key=lambda c: c.get("name", ""))
    rest = [c for c in channels if c.get("category") not in CORE_CATEGORIES]
    # interleave by country so workers spread across countries/hosts
    # instead of queueing behind one country's slow lines
    by_country = {}
    for ch in rest:
        by_country.setdefault(ch.get("country") or ch.get("region") or "?", []).append(ch)
    for group in by_country.values():
        group.sort(key=lambda c: c.get("name", ""))
    interleaved = []
    groups = list(by_country.values())
    while groups:
        nxt = []
        for g in groups:
            interleaved.append(g.pop(0))
            if g:
                nxt.append(g)
        groups = nxt
    ordered_channels = core + interleaved
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(channel_task, ordered_channels))

    stats = {"probed": 0, "verified": 0, "manifest_ok": 0, "dead": 0,
             "unknown": 0, "skipped": 0, "unique_urls": len(cache),
             "target_per_channel": target}
    for ch in channels:
        for line in ch["lines"]:
            status = (line.get("probe") or {}).get("status", "skipped")
            if status == "skipped":
                stats["skipped"] += 1
            else:
                stats["probed"] += 1
                stats[status] = stats.get(status, 0) + 1
    return stats
