# -*- coding: utf-8 -*-
"""Aggregation pipeline: fetch -> parse -> resolve/merge -> probe -> emit."""
from __future__ import annotations

import datetime
import json
import os

from . import emit as emit_mod
from .fetch import fetch_source
from .models import is_pseudo, make_line
from .normalize import ChannelResolver
from .parse import parse_playlist
from .probe import probe_channels


def load_config(config_dir: str) -> dict:
    cfg = {}
    for name in ("settings", "sources", "channels", "categories"):
        path = os.path.join(config_dir, name + ".json")
        with open(path, encoding="utf-8") as f:
            cfg[name] = json.load(f)
    return cfg


def _expand_lives(entries: list, source: dict, cache_dir, depth: int = 0) -> list:
    """Expand TVBox-JSON lives entries by fetching referenced playlists."""
    if depth > 1:
        return []
    expanded = []
    for e in entries:
        if e.get("group") != "__lives__":
            expanded.append(e)
            continue
        sub_source = dict(source)
        sub_source["url"] = e["url"]
        sub_source["mirrors"] = []
        fetched = fetch_source(sub_source, cache_dir=cache_dir)
        if not fetched["ok"]:
            continue
        _, sub_entries = parse_playlist(fetched["text"], "auto")
        expanded.extend(_expand_lives(sub_entries, source, cache_dir, depth + 1))
    return expanded


def run(config_dir: str = "config", out_dir: str = "output", do_probe: bool = False,
        probe_cap: int = 0, probe_timeout: int = 7, only_region: str | None = None,
        only_sources: list | None = None, cache_dir: str | None = ".cache",
        local_sources: list | None = None) -> dict:
    cfg = load_config(config_dir)
    settings = cfg["settings"]
    resolver = ChannelResolver(cfg["channels"], cfg["categories"])

    all_sources = cfg["sources"].get("sources", [])
    if local_sources:
        sources = local_sources
    elif only_sources:
        # an explicit --source request overrides the enabled flag
        sources = [s for s in all_sources if s["id"] in only_sources]
    else:
        sources = [s for s in all_sources if s.get("enabled", True)]
    if only_region:
        sources = [s for s in sources if s.get("region", "cn") == only_region]
    sources.sort(key=lambda s: s.get("priority", 999))

    channels = {}  # channel id -> {**canonical, lines: [], _line_index: {url: line}}
    source_reports = []

    for source in sources:
        fetched = fetch_source(source, cache_dir=cache_dir)
        rep = {
            "id": source["id"], "name": source.get("name", source["id"]),
            "region": source.get("region", "cn"), "fetch_ok": fetched["ok"],
            "from_cache": fetched.get("from_cache", False),
            "used_url": fetched.get("used_url", ""), "status": fetched.get("status"),
            "latency_ms": fetched.get("latency_ms"), "error": fetched.get("error", ""),
            "entries": 0, "channels_contributed": 0, "lines_contributed": 0,
        }
        if not fetched["ok"]:
            source_reports.append(rep)
            continue
        fmt_used, entries = parse_playlist(fetched["text"], source.get("format", "auto"))
        entries = _expand_lives(entries, source, cache_dir)
        rep["format"] = fmt_used
        rep["entries"] = len(entries)
        contributed_channels = set()
        for e in entries:
            name = (e.get("name") or "").strip()
            url = (e.get("url") or "").strip()
            if is_pseudo(name, url):
                continue
            ch = resolver.resolve(name, e.get("group", ""), source, entry=e)
            cid = ch["id"]
            if cid not in channels:
                merged = dict(ch)
                merged["lines"] = []
                merged["_index"] = {}
                if e.get("logo"):
                    merged["logo"] = e["logo"]
                if e.get("country"):
                    merged["country"] = e["country"]
                if e.get("language"):
                    merged["language"] = e["language"]
                channels[cid] = merged
            bucket = channels[cid]
            if not bucket.get("logo") and e.get("logo"):
                bucket["logo"] = e["logo"]
            if url in bucket["_index"]:
                existing = bucket["_index"][url]
                if source["id"] not in existing["sources"]:
                    existing["sources"].append(source["id"])
                continue
            line = make_line(url, source["id"], int(source.get("priority", 999)),
                             name, e.get("group", ""))
            line["_cat"] = ch["category"]
            bucket["lines"].append(line)
            bucket["_index"][url] = line
            contributed_channels.add(cid)
            rep["lines_contributed"] += 1
        rep["channels_contributed"] = len(contributed_channels)
        source_reports.append(rep)

    all_lines = []
    for bucket in channels.values():
        all_lines.extend(bucket["lines"])

    probe_stats = {}
    if do_probe:
        probe_stats = probe_channels(
            list(channels.values()), timeout=probe_timeout,
            workers=int(settings.get("probe_workers", 32)),
            target=int(settings.get("probe_target_lines", 3)),
            max_total=probe_cap if probe_cap > 0 else int(settings.get("probe_max_total", 30000)))

    # finalise: keep every line (the full playlist is unfiltered; the
    # live playlist filters by probe status at emit time)
    lines_dead = 0
    lines_live = 0
    by_region = {}
    for bucket in channels.values():
        for line in bucket["lines"]:
            line.pop("_cat", None)
            status = (line.get("probe") or {}).get("status")
            if status == "dead":
                lines_dead += 1
            if status != "dead":
                lines_live += 1
        bucket.pop("_index", None)
        if bucket["lines"]:
            by_region.setdefault(bucket["region"], []).append(bucket)
    for region in by_region:
        by_region[region].sort(key=resolver.channel_sort_key)

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    beijing = now_utc + datetime.timedelta(hours=8)
    report = {
        "generated_at_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "generated_at_beijing": beijing.strftime("%Y-%m-%d %H:%M CST"),
        "probe_enabled": do_probe,
        "probe": probe_stats,
        "sources": source_reports,
        "totals": {
            "channels": sum(len(v) for v in by_region.values()),
            "lines": len(all_lines),
            "lines_live": lines_live,
            "lines_dead": lines_dead,
            "by_region": {r: {"channels": len(v),
                              "lines": sum(len(c["lines"]) for c in v)}
                          for r, v in by_region.items()},
        },
    }
    emitted = emit_mod.emit_all(by_region, resolver, settings, out_dir, report)
    report["emitted"] = emitted
    # rewrite report.json now that emitted is known
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return report
