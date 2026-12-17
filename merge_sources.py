#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tv-live aggregator entrypoint.

Merge many live-TV playlists into one channel list where each channel
carries the lines from every source that provides it.

Usage:
  python3 merge_sources.py --fetch --out output            # aggregate config/sources.json
  python3 merge_sources.py --fetch --probe --out output    # + probe lines, emit verified.*
  python3 merge_sources.py --fetch --only overseas         # one region only
  python3 merge_sources.py --lc lc.m3u --vb vb.txt         # legacy two-file mode

Adding a source: append an entry to config/sources.json (id, url, format,
region, priority). No code change needed. See README.md.
"""
import argparse
import json
import sys

from aggregator.pipeline import run


def main():
    ap = argparse.ArgumentParser(description="Merge live-TV sources into aggregated playlists.")
    ap.add_argument("--config", default="config", help="config directory")
    ap.add_argument("--out", default="output", help="output directory")
    ap.add_argument("--fetch", action="store_true",
                    help="fetch upstream sources (default behaviour; kept for compatibility)")
    ap.add_argument("--probe", action="store_true", help="probe lines and emit verified playlists")
    ap.add_argument("--probe-cap", type=int, default=0, help="safety cap on total probes (0 = settings default)")
    ap.add_argument("--probe-timeout", type=int, default=7, help="per-line probe timeout seconds")
    ap.add_argument("--only", choices=["cn", "overseas"], help="only aggregate one region")
    ap.add_argument("--source", action="append", dest="sources",
                    help="only aggregate this source id (repeatable)")
    ap.add_argument("--no-cache", action="store_true", help="disable last-good fetch cache")
    # legacy two-file mode (original script interface)
    ap.add_argument("--lc", help="legacy: local Lightconer live.m3u")
    ap.add_argument("--vb", help="legacy: local vbskycn iptv4.txt")
    args = ap.parse_args()

    local_sources = None
    if args.lc or args.vb:
        local_sources = []
        if args.lc:
            local_sources.append({"id": "lightconer-local", "name": "Lightconer (local)",
                                  "url": "file://" + args.lc, "format": "m3u",
                                  "region": "cn", "priority": 10, "enabled": True})
        if args.vb:
            local_sources.append({"id": "zbds-local", "name": "zbds (local)",
                                  "url": "file://" + args.vb, "format": "txt",
                                  "region": "cn", "priority": 20, "enabled": True})

    report = run(
        config_dir=args.config,
        out_dir=args.out,
        do_probe=args.probe,
        probe_cap=args.probe_cap,
        probe_timeout=args.probe_timeout,
        only_region=args.only,
        only_sources=args.sources,
        cache_dir=None if args.no_cache else ".cache",
        local_sources=local_sources,
    )
    totals = report["totals"]
    print(f"channels={totals['channels']} lines={totals['lines']} "
          f"live={totals['lines_live']} dead={totals['lines_dead']}")
    for s in report["sources"]:
        state = "OK" if s["fetch_ok"] else "FAILED"
        if s.get("from_cache"):
            state = "CACHE"
        print(f"  [{state}] {s['id']}: entries={s['entries']} "
              f"channels+={s['channels_contributed']} lines+={s['lines_contributed']}"
              + (f" error={s['error']}" if s.get("error") and not s["fetch_ok"] else ""))
    if report.get("probe"):
        p = report["probe"]
        print(f"probe: probed={p.get('probed', 0)} verified={p.get('verified', 0)} "
              f"manifest_ok={p.get('manifest_ok', 0)} dead={p.get('dead', 0)} "
              f"unknown={p.get('unknown', 0)}")
    failed = [s for s in report["sources"] if not s["fetch_ok"]]
    if failed and len(failed) == len(report["sources"]):
        print("all sources failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
