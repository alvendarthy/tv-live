# -*- coding: utf-8 -*-
"""Channel-name normalisation and canonical channel resolution.

This is where "the same channel from several sources" becomes ONE channel:
every raw name is cleaned, looked up in the alias table (config/channels.json),
then passed through rule-based mappers (CCTV numbering, satellite names).
Anything still unmatched becomes its own channel, categorised from the
source group via the group map (config/categories.json).
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- cleaning
_TAG_RE = re.compile(r"[「【\[][^」】\]]*[」】\]]")
_SPACE_RE = re.compile(r"\s+")
_SUFFIX_RE = re.compile(r"(高清|HD|频道|电视台)$", re.IGNORECASE)


def clean_name(name: str) -> str:
    n = (name or "").strip()
    n = n.replace("－", "-").replace("＋", "+").replace("　", " ").replace("｜", "|")
    n = _TAG_RE.sub("", n)  # drop source tags like 「老刘备」
    n = _SPACE_RE.sub("", n)
    return n.strip()


def alias_key(name: str) -> str:
    k = clean_name(name).upper()
    k = k.replace("-", "").replace("_", "").replace("·", "")
    return k


# ---------------------------------------------------------------- CCTV rules
_CCTV_SUFFIXES = (
    "综合|财经|综艺|中文国际|体育赛事|体育|电影|国防军事|电视剧|纪录|科教|戏曲|"
    "社会与法|新闻|少儿|音乐|奥林匹克|农业农村|纪录片|第一剧场|风云剧场|风云足球|"
    "风云音乐|怀旧剧场|高尔夫网球|女性时尚|世界地理|兵器科技|文化精品|电视指南|"
    "央视台球|梨园|精品"
)
_CCTV_NUM_RE = re.compile(r"^CCTV[-_]?(\d{1,2})(\+|PLUS)?(?:" + _CCTV_SUFFIXES + r")?$", re.IGNORECASE)
_CCTV_CN_NUM = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
    "九": 9, "十": 10, "十一": 11, "十二": 12, "十三": 13, "十四": 14,
    "十五": 15, "十六": 16, "十七": 17,
}
_CCTV_TAO_RE = re.compile(r"^(?:央视|CCTV)?(十[一二三四五六七]?|[一二三四五六七八九十])套$")
_CCTV_PAID = [
    "风云足球", "风云剧场", "风云音乐", "怀旧剧场", "第一剧场", "高尔夫网球",
    "女性时尚", "世界地理", "兵器科技", "文化精品", "电视指南", "央视台球",
    "央视精品", "梨园", "卫生健康", "中国天气",
]


def cctv_canonical(cleaned: str):
    """Return canonical CCTV channel name or None."""
    upper = cleaned.upper()
    if "欧洲" in cleaned and upper.startswith("CCTV"):
        return "CCTV4欧洲"
    if "美洲" in cleaned and upper.startswith("CCTV"):
        return "CCTV4美洲"
    m = _CCTV_NUM_RE.match(cleaned)
    if m:
        num = int(m.group(1))
        plus = "+" if m.group(2) else ""
        quality = ""
        if "8K" in upper:
            quality = " 8K"
        elif "4K" in upper:
            quality = " 4K"
        return f"CCTV{num}{plus}{quality}"
    m = _CCTV_TAO_RE.match(cleaned)
    if m and m.group(1) in _CCTV_CN_NUM:
        return f"CCTV{_CCTV_CN_NUM[m.group(1)]}"
    for paid in _CCTV_PAID:
        if paid in cleaned and ("CCTV" in upper or "央视" in cleaned or cleaned == paid):
            return "CCTV" + paid
    if upper.startswith("CGTN"):
        rest = cleaned[4:].replace("-", "").replace(" ", "")
        rest = rest.replace("纪录片", "纪录").replace("记录", "纪录")
        return "CGTN" + rest if rest else "CGTN"
    return None


_SAT_RE = re.compile(r"([\u4e00-\u9fa5]{2,5}卫视)")


def satellite_canonical(cleaned: str):
    m = _SAT_RE.search(cleaned)
    if not m:
        return None
    base = m.group(1)
    upper = cleaned.upper()
    if "8K" in upper:
        return base + " 8K"
    if "4K" in upper:
        return base + " 4K"
    return base


# ---------------------------------------------------------------- resolver
class ChannelResolver:
    def __init__(self, channels_cfg: dict, categories_cfg: dict):
        self.channels = {}  # id -> canonical channel dict
        self.alias_index = {}  # alias_key -> id
        self.categories = categories_cfg.get("categories", {})
        self.group_map = categories_cfg.get("group_map", {})
        self.group_contains = categories_cfg.get("group_contains", [])
        for ch in channels_cfg.get("channels", []):
            self._register(ch)

    def _register(self, ch: dict):
        cid = ch["id"]
        self.channels[cid] = {
            "id": cid,
            "name": ch.get("name", cid),
            "region": ch.get("region", "cn"),
            "category": ch.get("category", "other"),
            "tvg_id": ch.get("tvg_id", ch.get("name", cid)),
            "logo": ch.get("logo", ""),
            "country": ch.get("country", ""),
            "language": ch.get("language", ""),
            "order": ch.get("order", 9999),
        }
        for alias in [ch.get("name", "")] + list(ch.get("aliases") or []):
            if alias:
                self.alias_index[alias_key(alias)] = cid

    def category_for_group(self, group: str, source_group_map: dict | None = None) -> str:
        g = (group or "").strip()
        if source_group_map and g in source_group_map:
            return source_group_map[g]
        if g in self.group_map:
            return self.group_map[g]
        for part in re.split(r"[;/]", g):
            part = part.strip()
            if part in self.group_map:
                return self.group_map[part]
        for needle, cat in self.group_contains:
            if needle in g:
                return cat
        return "other"

    def resolve(self, raw_name: str, raw_group: str, source: dict, entry: dict | None = None) -> dict:
        """Resolve a raw (name, group) from a source to a canonical channel."""
        cleaned = clean_name(raw_name)
        key = alias_key(cleaned)
        if key in self.alias_index:
            return self.channels[self.alias_index[key]]
        region = source.get("region", "cn")
        # Overseas: iptv-org style tvg-id "Name.cc@SD" identifies the channel
        # across quality variants; merge SD/HD lines under one channel and
        # derive the country code for by-country outputs.
        if region == "overseas" and entry:
            m = re.match(r"^(.+)\.([a-z]{2})@", entry.get("tvg_id", "") or "")
            if m:
                base_id, cc = m.group(1), m.group(2).upper()
                cid = f"overseas:{base_id.lower()}"
                if cid not in self.channels:
                    display = re.sub(r"\s*\(\d+p\)\s*$", "", raw_name.strip())
                    display = re.sub(r"\s+(HD|SD|FHD|UHD)$", "", display).strip() or base_id
                    self._register({
                        "id": cid, "name": display, "region": "overseas",
                        "category": self.category_for_group(raw_group, source.get("group_map")),
                        "tvg_id": base_id, "country": cc,
                        "language": entry.get("language", ""),
                        "aliases": [cleaned, raw_name],
                    })
                else:
                    self.alias_index[key] = cid
                return self.channels[cid]
        canon = None
        category = None
        if region == "cn":
            canon = cctv_canonical(cleaned)
            if canon:
                category = "cctv"
            else:
                canon = satellite_canonical(cleaned)
                if canon:
                    category = "satellite"
        if canon:
            cid = f"{region}:{canon}"
            if cid not in self.channels:
                self._register({
                    "id": cid, "name": canon, "region": region, "category": category,
                    "tvg_id": canon, "aliases": [cleaned, raw_name],
                })
            else:
                self.alias_index[key] = cid
            return self.channels[cid]
        # Fallback: cleaned name is its own channel.
        display = _SUFFIX_RE.sub("", cleaned) if region == "cn" else cleaned
        if not display:
            display = cleaned
        cid = f"{region}:{display}"
        if cid not in self.channels:
            cat = self.category_for_group(raw_group, source.get("group_map"))
            self._register({
                "id": cid, "name": display, "region": region, "category": cat,
                "tvg_id": display, "aliases": [cleaned, raw_name],
            })
        else:
            self.alias_index[key] = cid
        return self.channels[cid]

    def category_order(self, category: str) -> int:
        return (self.categories.get(category) or {}).get("order", 999)

    def category_title(self, category: str, region: str) -> str:
        info = self.categories.get(category) or {}
        if region == "overseas":
            return info.get("title_en") or info.get("title") or category
        return info.get("title") or category

    def channel_sort_key(self, ch: dict):
        name = ch["name"]
        m = re.match(r"CCTV(\d+)(\+)?", name)
        if m:
            sub = (0, int(m.group(1)), 1 if m.group(2) else 0, name)
        elif name.startswith("CGTN"):
            sub = (1, 0, 0, name)
        elif name.startswith("CCTV"):
            sub = (2, 0, 0, name)
        else:
            sub = (3, 0, 0, name)
        return (self.category_order(ch["category"]), ch.get("order", 9999), sub)
