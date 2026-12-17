# -*- coding: utf-8 -*-
"""Output emitters: one flat aggregated playlist set, TVBox lives, reports.

Output layout (output/, flat — no subdirectories):
    live.m3u / live.txt    probed playlist: confirmed-dead lines removed,
                           verified lines first; 403/timeout lines (which
                           may play on other networks) kept after them
    full.m3u / full.txt    unfiltered playlist: every aggregated line
    <category>.m3u|txt     CN per-category playlists (probed, like live)
    overseas-<cat>.m3u|txt overseas per-category playlists (probed)
    overseas-<cc>.m3u|txt  overseas per-country (only when the overseas
                           group style is country / country_category)
    tvbox.json             TVBox lives entries for the playlists above
    report.json / report.md
    index.md               subscription URL index

External users pick live (filtered) or full (unfiltered). Probing runs
on aiserver (CN network vantage), matching TV-side network conditions.

Overseas channels live in the same live.m3u as CN channels; they are
distinguished by their group-title categories (settings
``overseas_group_style``: "category" -> 海外·新闻， "country" -> 海外·US,
"country_category" -> 海外·US·新闻） and by tvg-country attributes.

M3U/TXT bodies carry no timestamps, so git only sees a diff when the
channel/line set actually changes.
"""
from __future__ import annotations

import json
import os
import re

from .models import cap_lines

VERIFIED_STATUSES = ("verified", "manifest_ok")


def _logo_for(ch: dict, settings: dict) -> str:
    region_cfg = (settings.get("regions") or {}).get(ch["region"]) or {}
    template = region_cfg.get("logo_template", "")
    if template:
        return template.replace("{name}", ch["name"])
    return ch.get("logo", "")


def _epg_header(settings: dict) -> str:
    cn_cfg = (settings.get("regions") or {}).get("cn") or {}
    epg = cn_cfg.get("epg", "")
    return '#EXTM3U x-tvg-url="%s"' % epg if epg else "#EXTM3U"


def group_for(ch: dict, resolver, settings: dict) -> str:
    """Playlist group title for a channel (TVBox category)."""
    title = resolver.category_title(ch["category"], "cn")
    if ch["region"] != "overseas":
        return title
    style = settings.get("overseas_group_style", "category")
    country = (ch.get("country") or "").upper()
    if style == "country":
        return f"海外·{country}" if country else "海外·其他"
    if style == "country_category":
        return f"海外·{country}·{title}" if country else f"海外·{title}"
    return f"海外·{title}"


def _sort_channels(channels: list, resolver, settings: dict) -> list:
    style = settings.get("overseas_group_style", "category")

    def key(ch):
        region_rank = 0 if ch["region"] == "cn" else 1
        cat_order = resolver.category_order(ch["category"])
        country = (ch.get("country") or "").upper()
        if ch["region"] == "overseas" and style in ("country", "country_category"):
            group_key = (country, cat_order)
        else:
            group_key = ("", cat_order)
        return (region_rank, group_key, resolver.channel_sort_key(ch))

    return sorted(channels, key=key)


def render_m3u(channels: list, resolver, settings: dict,
               verified_only: bool = False, max_lines: int = 10,
               include_dead: bool = False) -> str:
    out = [_epg_header(settings)]
    for ch in _sort_channels(channels, resolver, settings):
        lines = cap_lines(list(ch["lines"]), max_lines, include_dead=include_dead)
        if verified_only:
            lines = [l for l in lines if (l.get("probe") or {}).get("status") in VERIFIED_STATUSES]
        if not lines:
            continue
        group = group_for(ch, resolver, settings)
        logo = _logo_for(ch, settings)
        for line in lines:
            attrs = ['group-title="%s"' % group, 'tvg-id="%s"' % ch["tvg_id"],
                     'tvg-name="%s"' % ch["name"]]
            if logo:
                attrs.append('tvg-logo="%s"' % logo)
            if ch.get("country"):
                attrs.append('tvg-country="%s"' % ch["country"])
            if ch.get("language"):
                attrs.append('tvg-language="%s"' % ch["language"])
            out.append("#EXTINF:-1 " + " ".join(attrs) + "," + ch["name"])
            out.append(line["url"])
    return "\n".join(out) + "\n"


def render_txt(channels: list, resolver, settings: dict, max_lines: int = 10,
               verified_only: bool = False, include_dead: bool = False) -> str:
    out = []
    current_group = None
    for ch in _sort_channels(channels, resolver, settings):
        lines = cap_lines(list(ch["lines"]), max_lines, include_dead=include_dead)
        if verified_only:
            lines = [l for l in lines if (l.get("probe") or {}).get("status") in VERIFIED_STATUSES]
        if not lines:
            continue
        group = group_for(ch, resolver, settings)
        if group != current_group:
            out.append(f"{group},#genre#")
            current_group = group
        for line in lines:
            out.append(f'{ch["name"]},{line["url"]}')
    return "\n".join(out) + "\n"


def _write(path: str, text: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", (text or "").strip().lower()).strip("-")
    return s or "other"


def emit_all(channels_by_region: dict, resolver, settings: dict, out_dir: str,
             report: dict) -> list:
    """Write every output file (flat). Returns emitted playlist descriptors."""
    max_lines = int(settings.get("max_lines_per_channel", 10))
    emitted = []

    def emit_playlist(rel_name: str, channels: list, name: str,
                      verified_only: bool = False, cap: int | None = None,
                      include_dead: bool = False):
        if not channels:
            return
        use_cap = max_lines if cap is None else cap
        m3u = render_m3u(channels, resolver, settings, verified_only, use_cap,
                         include_dead=include_dead)
        if m3u.count("#EXTINF") == 0:
            return
        _write(os.path.join(out_dir, rel_name + ".m3u"), m3u)
        emitted.append({"name": name, "path": rel_name + ".m3u",
                        "lines": m3u.count("#EXTINF"),
                        "channels": len({l.rsplit(",", 1)[-1] for l in m3u.splitlines()
                                          if l.startswith("#EXTINF")})})
        _write(os.path.join(out_dir, rel_name + ".txt"),
               render_txt(channels, resolver, settings, use_cap,
                          verified_only=verified_only, include_dead=include_dead))

    all_channels = []
    for region in ("cn", "overseas"):
        all_channels.extend(channels_by_region.get(region, []))
    if not all_channels:
        _emit_tvbox(emitted, settings, out_dir)
        _emit_reports(report, emitted, settings, out_dir)
        return emitted

    # live = probed/filtered (confirmed-dead removed by cap_lines,
    # verified first by sort), full = unfiltered (every line incl. dead).
    # Users pick either. 403/timeout lines stay in live after verified
    # ones since they may play on other networks.
    # full is unfiltered and uncapped by default (0 = no per-channel cap
    # in cap_lines); a positive setting re-imposes a cap if ever wanted.
    full_cap = int(settings.get("full_max_lines_per_channel", 0))
    emit_playlist("live", all_channels, "全部频道（探活版）")
    emit_playlist("full", all_channels, "全部频道（完整版）",
                  cap=full_cap, include_dead=True)

    # flat per-category convenience playlists
    cn_cats, os_cats, os_countries = {}, {}, {}
    for ch in all_channels:
        if ch["region"] == "cn":
            cn_cats.setdefault(ch["category"], []).append(ch)
        else:
            os_cats.setdefault(ch["category"], []).append(ch)
            if ch.get("country"):
                os_countries.setdefault(ch["country"].upper(), []).append(ch)
    for cat in sorted(cn_cats, key=lambda c: resolver.category_order(c)):
        emit_playlist(_slug(cat), cn_cats[cat],
                      resolver.category_title(cat, "cn"))
    for cat in sorted(os_cats, key=lambda c: resolver.category_order(c)):
        emit_playlist(f"overseas-{_slug(cat)}", os_cats[cat],
                      f"海外·{resolver.category_title(cat, 'cn')}",
                      )
    style = settings.get("overseas_group_style", "category")
    if style in ("country", "country_category"):
        for cc in sorted(os_countries):
            emit_playlist(f"overseas-{cc.lower()}", os_countries[cc], f"海外·{cc}",
                          )

    _emit_tvbox(emitted, settings, out_dir)
    _emit_reports(report, emitted, settings, out_dir)
    return emitted


def _cdn_url(settings: dict, rel_path: str) -> str:
    base = settings.get("cdn_base", "").rstrip("/")
    return f"{base}/output/{rel_path}" if base else f"output/{rel_path}"


def _emit_tvbox(emitted: list, settings: dict, out_dir: str):
    cn_cfg = (settings.get("regions") or {}).get("cn") or {}
    lives = []
    for item in emitted:
        lives.append({
            "name": item["name"],
            "type": 0,
            "url": _cdn_url(settings, item["path"]),
            "playerType": 1,
            "epg": cn_cfg.get("epg_template", "https://epg.112114.xyz/?ch={name}&date={date}"),
            "logo": cn_cfg.get("logo_template", ""),
        })
    _write(os.path.join(out_dir, "tvbox.json"),
           json.dumps({"lives": lives}, ensure_ascii=False, indent=2) + "\n")


def _emit_reports(report: dict, emitted: list, settings: dict, out_dir: str):
    _write(os.path.join(out_dir, "report.json"),
           json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = []
    lines.append("# tv-live 聚合报告")
    lines.append("")
    lines.append(f"- 生成时间：{report.get('generated_at_beijing', '')}（{report.get('generated_at_utc', '')}）")
    totals = report.get("totals", {})
    by_path = {item.get("path"): item for item in emitted}
    live_item = by_path.get("live.m3u", {})
    full_item = by_path.get("full.m3u", {})
    lines.append(f"- 合并结果：{totals.get('channels', 0)} 个频道、{totals.get('lines', 0)} 条线路"
                 f"（其中确认失效 {totals.get('lines_dead', 0)} 条）")
    lines.append(f"- live.m3u 实际收录：{live_item.get('channels', 0)} 个频道、{live_item.get('lines', 0)} 条线路"
                 f"（剔除确认失效线路，每频道上限 {settings.get('max_lines_per_channel', 10)} 条）")
    lines.append(f"- full.m3u 实际收录：{full_item.get('channels', 0)} 个频道、{full_item.get('lines', 0)} 条线路"
                 "（全部线路，不设每频道上限，含确认失效线路）")
    by_region = totals.get("by_region", {})
    if by_region:
        parts = [f"{r} {v.get('channels', 0)} 频道" for r, v in by_region.items()]
        lines.append(f"- 区域构成：{'；'.join(parts)}（全部合并在 live.m3u 一份结果里，海外频道以「海外·类别」分组）")
    lines.append("")
    lines.append("## 上游源")
    lines.append("")
    lines.append("| 源 | 区域 | 状态 | 条目 | 贡献频道 | 贡献线路 |")
    lines.append("|---|---|---|---|---|---|")
    for s in report.get("sources", []):
        status = "OK" if s.get("fetch_ok") else "FAILED"
        if s.get("from_cache"):
            status = "CACHE"
        lines.append(f"| {s.get('id')} | {s.get('region')} | {status} | {s.get('entries', 0)} "
                     f"| {s.get('channels_contributed', 0)} | {s.get('lines_contributed', 0)} |")
    probe = report.get("probe", {})
    if probe:
        lines.append("")
        lines.append("## 探活")
        lines.append("")
        lines.append(f"- 探活线路：{probe.get('probed', 0)}，可播（verified）{probe.get('verified', 0)}，"
                     f"清单可达 {probe.get('manifest_ok', 0)}，失效 {probe.get('dead', 0)}，"
                     f"未定 {probe.get('unknown', 0)}")
        lines.append("- 探活在 aiserver（国内网络）执行；403/超时线路可能在其他网络可播，"
                     "保留在 live 中排在可播线路之后，只有确认失效（404/410/非流内容）才从 live 剔除、仅留在 full。探活按频道早停：每频道探到足够可播线路即停。")
    lines.append("")
    lines.append("## 订阅文件")
    lines.append("")
    for item in emitted:
        lines.append(f"- {item['name']}：`{_cdn_url(settings, item['path'])}`")
    lines.append("")
    lines.append("完整订阅索引见 index.md；TVBox lives 片段见 tvbox.json。")
    _write(os.path.join(out_dir, "report.md"), "\n".join(lines) + "\n")

    idx = ["# 订阅索引", ""]
    idx.append("把下面任一地址填入 TVBox/影视仓的直播源或配置地址即可。live.m3u 是探活版（剔除确认失效线路、可播线路优先，探活在国内网络执行，每频道上限 10 条），full.m3u 是未过滤完整版（全部线路，不设每频道上限，含确认失效线路）；两者都包含全部频道（国内 + 海外），海外频道以「海外·类别」分组。")
    idx.append("")
    for item in emitted:
        idx.append(f"- **{item['name']}**（{item['channels']} 个频道 · {item['lines']} 条线路）")
        idx.append(f"  - CDN：`{_cdn_url(settings, item['path'])}`")
        raw_base = settings.get("raw_base", "").rstrip("/")
        if raw_base:
            idx.append(f"  - Raw：`{raw_base}/output/{item['path']}`")
    idx.append("")
    idx.append("- **TVBox lives 片段**：`%s`" % _cdn_url(settings, "tvbox.json"))
    _write(os.path.join(out_dir, "index.md"), "\n".join(idx) + "\n")
