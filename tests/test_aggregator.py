# -*- coding: utf-8 -*-
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aggregator.models import cap_lines, is_pseudo, make_line
from aggregator.normalize import ChannelResolver, cctv_canonical, clean_name, satellite_canonical
from aggregator.parse import parse_m3u, parse_playlist, parse_txt
from aggregator.pipeline import load_config, run

STAGING = os.path.join(os.path.dirname(__file__), "..")
CONFIG = os.path.join(STAGING, "config")

M3U = """#EXTM3U x-tvg-url="https://example.com/e.xml"
#EXTINF:-1 tvg-id="CCTV1" tvg-logo="https://example.com/CCTV1.png" group-title="央视频道",CCTV-1 综合
http://a.example.com/cctv1.m3u8
#EXTINF:-1 group-title="卫视频道",湖南卫视
http://a.example.com/hunan.m3u8
#EXTINF:-1 group-title="央视频道",2026-12-17 更新时间
http://a.example.com/pseudo.m3u8
"""

TXT = """央视频道,#genre#
CCTV1,http://b.example.com/cctv1.m3u8
CCTV1,http://b.example.com/cctv1b.m3u8
卫视频道,#genre#
湖南卫视HD,http://b.example.com/hunan.m3u8
支持作者,http://b.example.com/ad.m3u8
"""


class ParseTest(unittest.TestCase):
    def test_m3u(self):
        entries = parse_m3u(M3U)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["name"], "CCTV-1 综合")
        self.assertEqual(entries[0]["logo"], "https://example.com/CCTV1.png")

    def test_txt(self):
        entries = parse_txt(TXT)
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[2]["group"], "卫视频道")

    def test_detect(self):
        fmt, _ = parse_playlist(M3U)
        self.assertEqual(fmt, "m3u")
        fmt, _ = parse_playlist('{"lives":[{"name":"x","url":"http://e/x.txt"}]}')
        self.assertEqual(fmt, "tvbox_json")

    def test_pseudo(self):
        self.assertTrue(is_pseudo("支持作者", "http://e/a.m3u8"))
        self.assertTrue(is_pseudo("2026-12-17", "http://e/a.m3u8"))
        self.assertFalse(is_pseudo("CCTV1", "http://e/a.m3u8"))


class NormalizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = load_config(CONFIG)
        cls.resolver = ChannelResolver(cfg["channels"], cfg["categories"])

    def test_clean(self):
        self.assertEqual(clean_name("CCTV1「老刘备」"), "CCTV1")

    def test_cctv_rules(self):
        self.assertEqual(cctv_canonical("CCTV-5"), "CCTV5")
        self.assertEqual(cctv_canonical("CCTV13新闻"), "CCTV13")
        self.assertEqual(cctv_canonical("央视一套"), "CCTV1")
        self.assertEqual(cctv_canonical("CCTV5+体育赛事"), "CCTV5+")

    def test_satellite_rules(self):
        self.assertEqual(satellite_canonical("湖南卫视4K"), "湖南卫视 4K")
        self.assertEqual(satellite_canonical("浙江卫视HD"), "浙江卫视")

    def test_same_channel_merges(self):
        src = {"id": "s1", "region": "cn", "priority": 10}
        a = self.resolver.resolve("CCTV-1 综合", "央视频道", src)
        b = self.resolver.resolve("CCTV1", "央视频道", src)
        c = self.resolver.resolve("央视一套", "央视", src)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["id"], c["id"])
        self.assertEqual(a["name"], "CCTV1")

    def test_satellite_merges(self):
        src = {"id": "s1", "region": "cn", "priority": 10}
        a = self.resolver.resolve("湖南卫视", "卫视频道", src)
        b = self.resolver.resolve("湖南卫视HD", "卫视", src)
        self.assertEqual(a["id"], b["id"])


class MergeTest(unittest.TestCase):
    def test_cap_keeps_source_diversity(self):
        lines = []
        for i in range(5):
            lines.append(make_line(f"http://a/{i}.m3u8", "src-a", 10, "CCTV1", "央视"))
        lines.append(make_line("http://b/0.m3u8", "src-b", 20, "CCTV1", "央视"))
        capped = cap_lines(lines, 3)
        self.assertEqual(len(capped), 3)
        self.assertIn("src-b", {l["source_id"] for l in capped})

    def test_cap_drops_dead(self):
        dead = make_line("http://a/dead.m3u8", "src-a", 10, "CCTV1", "央视")
        dead["probe"] = {"status": "dead", "latency_ms": 5, "kind": "http-404"}
        alive = make_line("http://a/ok.m3u8", "src-a", 10, "CCTV1", "央视")
        capped = cap_lines([dead, alive], 10)
        self.assertEqual([l["url"] for l in capped], ["http://a/ok.m3u8"])


class PipelineTest(unittest.TestCase):
    def test_end_to_end_local_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            m3u_path = os.path.join(tmp, "a.m3u")
            txt_path = os.path.join(tmp, "b.txt")
            out_dir = os.path.join(tmp, "out")
            with open(m3u_path, "w", encoding="utf-8") as f:
                f.write(M3U)
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(TXT)
            local = [
                {"id": "a", "name": "A", "url": "file://" + m3u_path, "format": "m3u",
                 "region": "cn", "priority": 10, "enabled": True},
                {"id": "b", "name": "B", "url": "file://" + txt_path, "format": "txt",
                 "region": "cn", "priority": 20, "enabled": True},
            ]
            report = run(config_dir=CONFIG, out_dir=out_dir, do_probe=False,
                         cache_dir=None, local_sources=local)
            # CCTV1 (3 lines merged across sources) + 湖南卫视 (2 lines)
            self.assertEqual(report["totals"]["channels"], 2)
            self.assertEqual(report["totals"]["lines"], 5)
            for rel in ("live.m3u", "live.txt", "full.m3u", "full.txt", "cctv.m3u",
                        "satellite.m3u", "tvbox.json",
                        "report.json", "report.md", "index.md"):
                self.assertTrue(os.path.exists(os.path.join(out_dir, rel)), rel)
            # flat output: no subdirectories under output/
            self.assertEqual([d for d in os.listdir(out_dir)
                              if os.path.isdir(os.path.join(out_dir, d))], [])
            with open(os.path.join(out_dir, "live.m3u"), encoding="utf-8") as f:
                body = f.read()
            self.assertEqual(body.count(",CCTV1\n"), 3)
            self.assertEqual(body.count(",湖南卫视\n"), 2)

    def test_full_is_uncapped_and_emitted_counts_are_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_path = os.path.join(tmp, "many.m3u")
            out_dir = os.path.join(tmp, "out")
            with open(src_path, "w", encoding="utf-8") as f:
                f.write("#EXTM3U\n")
                for i in range(35):
                    f.write(f'#EXTINF:-1 group-title="央视",CCTV1\nhttp://a/{i}.m3u8\n')
            local = [{"id": "a", "name": "A", "url": "file://" + src_path,
                      "format": "m3u", "region": "cn", "priority": 10,
                      "enabled": True}]
            report = run(config_dir=CONFIG, out_dir=out_dir, do_probe=False,
                         cache_dir=None, local_sources=local)
            with open(os.path.join(out_dir, "full.m3u"), encoding="utf-8") as f:
                full = f.read()
            with open(os.path.join(out_dir, "live.m3u"), encoding="utf-8") as f:
                live = f.read()
            # full keeps every line (no per-channel cap); live caps at 10
            self.assertEqual(full.count("#EXTINF"), 35)
            self.assertEqual(live.count("#EXTINF"), 10)
            emitted = {i["path"]: i for i in report["emitted"]}
            self.assertEqual(emitted["full.m3u"]["lines"], 35)
            self.assertEqual(emitted["full.m3u"]["channels"], 1)
            self.assertEqual(emitted["live.m3u"]["lines"], 10)


if __name__ == "__main__":
    unittest.main()


class OverseasTest(unittest.TestCase):
    def test_iptvorg_tvg_id_merges_quality_variants(self):
        cfg = load_config(CONFIG)
        resolver = ChannelResolver(cfg["channels"], cfg["categories"])
        src = {"id": "iptv-org", "region": "overseas", "priority": 20}
        a = resolver.resolve("2M Monde (360p)", "General", src,
                             entry={"tvg_id": "2MMonde.ma@SD"})
        b = resolver.resolve("2M Monde HD", "General", src,
                             entry={"tvg_id": "2MMonde.ma@HD"})
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["country"], "MA")
        self.assertEqual(a["name"], "2M Monde")


class ProbeChannelsTest(unittest.TestCase):
    def test_early_stop_per_channel(self):
        from aggregator import probe as probe_mod
        calls = []

        def fake_probe(url, timeout=7):
            calls.append(url)
            if "dead" in url:
                return {"status": "dead", "latency_ms": 1, "kind": "http-404"}
            return {"status": "verified", "latency_ms": 1, "kind": "ts"}

        original = probe_mod.probe_line
        probe_mod.probe_line = fake_probe
        try:
            ch = {"name": "CCTV1", "category": "cctv", "lines": [
                make_line(f"http://a/{i}.m3u8", "s", 10, "CCTV1", "央视")
                for i in range(6)]}
            stats = probe_mod.probe_channels([ch], target=2)
        finally:
            probe_mod.probe_line = original
        self.assertEqual(stats["verified"], 2)
        self.assertEqual(stats["skipped"], 4)
        self.assertEqual(len(calls), 2)


class TestParallelProbe(unittest.TestCase):
    def test_country_interleave_and_host_limit(self):
        import aggregator.probe as probe_mod
        order = []
        host_cur = {}
        host_max = {}
        import threading
        lock = threading.Lock()
        orig = probe_mod.probe_line

        def fake(url, timeout=7):
            from urllib.parse import urlparse
            host = urlparse(url).netloc
            with lock:
                order.append(url)
                host_cur[host] = host_cur.get(host, 0) + 1
                host_max[host] = max(host_max.get(host, 0), host_cur[host])
            import time as _t
            _t.sleep(0.02)
            with lock:
                host_cur[host] -= 1
            return {"status": "verified", "latency_ms": 1, "kind": "fake"}

        probe_mod.probe_line = fake
        try:
            channels = []
            for cc in ("US", "DE"):
                for i in range(10):
                    channels.append({
                        "name": f"{cc}{i}", "category": "news", "country": cc,
                        "lines": [{"url": f"http://h-{cc.lower()}.example/{i}.m3u8",
                                   "priority": 10}]})
            stats = probe_mod.probe_channels(channels, workers=8, target=1)
        finally:
            probe_mod.probe_line = orig
        self.assertEqual(stats["verified"], 20)
        self.assertTrue(all(v <= 6 for v in host_max.values()), host_max)
        first8 = order[:8]
        countries = {"US" if "h-us" in u else "DE" for u in first8}
        self.assertEqual(countries, {"US", "DE"})  # both countries early
