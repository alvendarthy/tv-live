# -*- coding: utf-8 -*-
"""Playlist parsers: M3U, TVBox TXT, TVBox JSON (lives). Stdlib only.

Every parser returns a list of raw entries:
    {"name": str, "group": str, "url": str, "logo": str, "tvg_id": str}
Channel-name normalisation happens later (normalize.py); parsers stay dumb.
"""
from __future__ import annotations

import json
import re

_ATTR_RE = re.compile(r'([A-Za-z0-9_-]+)="([^"]*)"')


def detect_format(text: str, hint: str = "auto") -> str:
    if hint and hint != "auto":
        return hint
    head = text.lstrip()[:2000]
    if head.startswith("{") or head.startswith("["):
        return "tvbox_json"
    if "#EXTM3U" in head or "#EXTINF" in head:
        return "m3u"
    return "txt"


def parse_m3u(text: str) -> list:
    entries = []
    cur_group = ""
    pending = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTGRP:"):
            cur_group = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#EXTINF"):
            attrs = dict(_ATTR_RE.findall(line))
            name = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            group = attrs.get("group-title") or cur_group
            cur_group = group
            pending = {
                "name": name,
                "group": group,
                "logo": attrs.get("tvg-logo", ""),
                "tvg_id": attrs.get("tvg-id", ""),
                "country": attrs.get("tvg-country", ""),
                "language": attrs.get("tvg-language", ""),
            }
            continue
        if line.startswith("#"):
            continue
        if pending is None:
            continue
        pending["url"] = line
        entries.append(pending)
        pending = None
    return entries


def parse_txt(text: str) -> list:
    entries = []
    cur_group = ""
    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        if line.endswith(",#genre#"):
            cur_group = line[: -len(",#genre#")].strip()
            continue
        if "," not in line:
            continue
        name, rest = line.split(",", 1)
        name = name.strip()
        # TVBox txt sometimes packs several lines as url1#url2
        for url in rest.strip().split("#"):
            url = url.strip()
            if "://" in url:
                entries.append({"name": name, "group": cur_group, "url": url,
                                "logo": "", "tvg_id": "", "country": "", "language": ""})
    return entries


def parse_tvbox_json(text: str) -> list:
    """Return lives entries as pseudo-entries whose url points at a playlist.

    The pipeline expands these one level (fetch + parse the referenced
    playlist). Entries are marked with group='__lives__:<name>'.
    """
    entries = []
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return entries
    lives = data.get("lives") if isinstance(data, dict) else None
    if not lives:
        return entries
    for lv in lives:
        url = (lv.get("url") or "").strip()
        if url:
            entries.append({"name": lv.get("name", ""), "group": "__lives__",
                            "url": url, "logo": "", "tvg_id": "", "country": "", "language": ""})
    return entries


def parse_playlist(text: str, fmt: str = "auto") -> tuple:
    """Parse text; returns (format_used, entries)."""
    used = detect_format(text, fmt)
    if used == "m3u":
        return used, parse_m3u(text)
    if used == "tvbox_json":
        return used, parse_tvbox_json(text)
    return used, parse_txt(text)
