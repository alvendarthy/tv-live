# -*- coding: utf-8 -*-
"""Data model helpers for the aggregator (plain dicts, stdlib only)."""
from __future__ import annotations

import re
from urllib.parse import urlparse

PROBE_RANK = {"verified": 0, "manifest_ok": 1, "unknown": 2, "skipped": 2, "dead": 3}
PROTOCOL_RANK = {"https": 0, "http": 1, "rtmp": 2, "rtp": 3, "udp": 3, "mitv": 4}


def protocol_of(url: str) -> str:
    return (urlparse(url).scheme or "").lower()


def make_line(url: str, source_id: str, priority: int, orig_name: str, orig_group: str) -> dict:
    return {
        "url": url.strip(),
        "source_id": source_id,
        "priority": priority,
        "protocol": protocol_of(url),
        "orig_name": orig_name,
        "orig_group": orig_group,
        "probe": {"status": "skipped", "latency_ms": None, "kind": ""},
        "sources": [source_id],
    }


def line_sort_key(line: dict):
    probe = line.get("probe") or {}
    status = probe.get("status", "skipped")
    latency = probe.get("latency_ms")
    return (
        PROBE_RANK.get(status, 2),
        line.get("priority", 999),
        latency if latency is not None else 10**9,
        PROTOCOL_RANK.get(line.get("protocol", ""), 5),
        line.get("url", ""),
    )


def cap_lines(lines: list, max_lines: int, include_dead: bool = False) -> list:
    """Sort lines and cap them, keeping source diversity.

    First take the best line of each source (in sorted order), then fill the
    remaining slots with the next-best lines. Dead lines are dropped unless
    include_dead (the unfiltered full playlist keeps them, sorted last).
    """
    alive = list(lines) if include_dead else [
        l for l in lines if (l.get("probe") or {}).get("status") != "dead"]
    alive.sort(key=line_sort_key)
    if max_lines <= 0 or len(alive) <= max_lines:
        return alive
    picked, seen_sources = [], set()
    for line in alive:
        if line["source_id"] not in seen_sources:
            picked.append(line)
            seen_sources.add(line["source_id"])
        if len(picked) >= max_lines:
            return picked
    for line in alive:
        if line not in picked:
            picked.append(line)
        if len(picked) >= max_lines:
            break
    picked.sort(key=line_sort_key)
    return picked


_DATE_RE = re.compile(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}")
_TIME_RE = re.compile(r"^\d{1,2}:\d{2}")
_PSEUDO_NAMES = {"支持作者", "更新时间", "公告", "声明", "www.izbds.com", "更新频道"}


def is_pseudo(name: str, url: str) -> bool:
    """True for playlist housekeeping entries that are not real channels."""
    if not url or "://" not in url:
        return True
    if "127.0.0.1" in url or "localhost" in url:
        return True
    low = (name or "").strip().lower()
    if not low:
        return True
    if "更新" in name and ("频道" in name or "时间" in name):
        return True
    if low in _PSEUDO_NAMES or "izbds.com" in low:
        return True
    if _DATE_RE.match(low) or _TIME_RE.match(low):
        return True
    return False
