#!/usr/bin/env python3
"""Merge two live-TV playlists (Lightconer/TVBox-Sources M3U + vbskycn/iptv TXT)
into a single channel list where each channel carries the lines from both sources.

Usage:
  python3 merge_sources.py --lc lc.m3u --vb vb.txt --out output
  python3 merge_sources.py --fetch --out output          # download upstreams first
"""
import argparse
import os
import re
import sys
import urllib.request

LC_URL = "https://raw.githubusercontent.com/Lightconer/TVBox-Sources/main/output/live.m3u"
VB_URL = "https://live.zbds.top/tv/iptv4.txt"
EPG_URL = "http://epg.51zmt.top:8000/e.xml"

# vbskycn groups -> Lightconer groups (only when the group does not exist upstream)
GROUP_MAP = {
    "央视频道": "央视频道",
    "卫视频道": "卫视频道",
    "地方频道": "地方频道",
    "电影频道": "电影剧场",
    "儿童频道": "少儿频道",
    "音乐频道": "戏曲音乐",
    "纪录频道": "纪录频道",
    "解说频道": "解说频道",
    "数字频道": "数字频道",
    "春晚频道": "春晚频道",
}


def norm_key(name: str) -> str:
    k = name.strip()
    k = k.replace("－", "-").replace("＋", "+").replace("　", " ")
    k = re.sub(r"\s+", "", k).upper()
    # CCTV1 / CCTV-1 / CCTV 1 -> CCTV1 ; keep + suffix
    k = re.sub(r"^CCTV[-_]?", "CCTV", k)
    return k


def is_pseudo(name: str, url: str) -> bool:
    if not url.startswith(("http://", "https://")):
        return True
    if "127.0.0.1" in url or "localhost" in url:
        return True
    low = name.strip().lower()
    if "更新" in name and ("频道" in name or "时间" in name):
        return True
    if low in {"支持作者", "更新时间", "公告", "声明", "www.izbds.com"}:
        return True
    if "izbds.com" in low:
        return True
    if re.match(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}", low) or re.match(r"^\d{1,2}:\d{2}", low):
        return True
    return False


def parse_m3u(text: str):
    """Return (groups: list[str], channels: dict[key] -> dict(name,logo,tvgid,urls), group_order: dict[group]->[key])."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    groups, group_order = [], {}
    channels = {}
    cur_group = "其他频道"
    pending = None  # (key, name, logo, tvgid, group)
    for line in lines:
        if line.startswith("#EXTGRP:"):
            cur_group = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([A-Za-z0-9_-]+)="([^"]*)"', line))
            m = re.search(r",\s*(.+)$", line)
            name = m.group(1).strip() if m else "?"
            grp = attrs.get("group-title") or cur_group
            cur_group = grp
            pending = (norm_key(name), name, attrs.get("tvg-logo", ""), attrs.get("tvg-id", ""), grp)
            continue
        if line.startswith("#"):
            continue
        url = line
        if pending is None:
            continue
        key, name, logo, tvgid, grp = pending
        pending = None
        if is_pseudo(name, url):
            continue
        if key not in channels:
            channels[key] = {"name": name, "logo": logo, "tvgid": tvgid or key, "urls": []}
        ch = channels[key]
        if logo and not ch["logo"]:
            ch["logo"] = logo
        if url not in ch["urls"]:
            ch["urls"].append(url)
        if grp not in group_order:
            groups.append(grp)
            group_order[grp] = []
        if key not in group_order[grp]:
            group_order[grp].append(key)
    return groups, group_order, channels


def parse_txt(text: str):
    groups, group_order = [], {}
    channels = {}
    cur_group = "其他频道"
    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.endswith(",#genre#"):
            cur_group = line[: -len(",#genre#")].strip()
            continue
        if "," not in line:
            continue
        name, url = line.split(",", 1)
        name, url = name.strip(), url.strip()
        if not name or not url:
            continue
        if is_pseudo(name, url):
            continue
        key = norm_key(name)
        if key not in channels:
            channels[key] = {"name": name, "logo": "", "tvgid": key, "urls": []}
        ch = channels[key]
        if url not in ch["urls"]:
            ch["urls"].append(url)
        if cur_group not in group_order:
            groups.append(cur_group)
            group_order[cur_group] = []
        if key not in group_order[cur_group]:
            group_order[cur_group].append(key)
    return groups, group_order, channels


def merge(base, extra):
    b_groups, b_order, b_ch = base
    e_groups, e_order, e_ch = extra

    added_urls = 0
    added_channels = 0
    matched_channels = 0
    for key, ech in e_ch.items():
        if key in b_ch:
            matched_channels += 1
            bch = b_ch[key]
            for u in ech["urls"]:
                if u not in bch["urls"]:
                    bch["urls"].append(u)
                    added_urls += 1
            if not bch["logo"] and ech["logo"]:
                bch["logo"] = ech["logo"]
        else:
            added_channels += 1
            b_ch[key] = ech
            # place into mapped/existing group
            for eg in e_groups:
                if key not in e_order[eg]:
                    continue
                target = GROUP_MAP.get(eg, eg)
                if target not in b_order:
                    b_groups.append(target)
                    b_order[target] = []
                if key not in b_order[target]:
                    b_order[target].append(key)
                break
    return b_groups, b_order, b_ch, {
        "matched_channels": matched_channels,
        "added_channels": added_channels,
        "added_urls": added_urls,
        "total_channels": len(b_ch),
        "total_urls": sum(len(c["urls"]) for c in b_ch.values()),
        "groups": len(b_groups),
    }


def build_outputs(groups, order, channels, stamp):
    m3u = [
        f'#EXTM3U x-tvg-url="{EPG_URL}" url-tvg="{EPG_URL}"',
        "#EXTENC:UTF-8",
        f"#PLAYLIST:Lightconer + vbskycn 合并直播源 (生成于 {stamp})",
    ]
    txt = [f"# 合并直播源：Lightconer/TVBox-Sources + vbskycn/iptv", f"# 生成时间：{stamp}", ""]
    for g in groups:
        if g not in order or not order[g]:
            continue
        m3u.append(f"#EXTGRP:{g}")
        txt.append(f"{g},#genre#")
        for key in order[g]:
            ch = channels[key]
            for u in ch["urls"]:
                attrs = [f'group-title="{g}"']
                if ch.get("tvgid"):
                    attrs.append(f'tvg-id="{ch["tvgid"]}"')
                if ch.get("logo"):
                    attrs.append(f'tvg-logo="{ch["logo"]}"')
                m3u.append(f'#EXTINF:-1 {" ".join(attrs)},{ch["name"]}')
                m3u.append(u)
                txt.append(f'{ch["name"]},{u}')
        txt.append("")
    return "\n".join(m3u) + "\n", "\n".join(txt).rstrip() + "\n"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (live-merge)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="ignore")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lc", help="local Lightconer live.m3u")
    ap.add_argument("--vb", help="local vbskycn iptv4.txt")
    ap.add_argument("--fetch", action="store_true", help="download upstream files")
    ap.add_argument("--out", default="output")
    args = ap.parse_args()

    lc_text = fetch(LC_URL) if args.fetch or not args.lc else open(args.lc, encoding="utf-8", errors="ignore").read()
    vb_text = fetch(VB_URL) if args.fetch or not args.vb else open(args.vb, encoding="utf-8", errors="ignore").read()

    base = parse_m3u(lc_text)
    extra = parse_txt(vb_text)
    merged = merge(base, extra)
    groups, order, channels, stats = merged
    import datetime
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    m3u, txt = build_outputs(groups, order, channels, stamp)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "live.m3u"), "w", encoding="utf-8") as f:
        f.write(m3u)
    with open(os.path.join(args.out, "live.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    print("stats:", stats)
    print("groups:", groups)


if __name__ == "__main__":
    main()
