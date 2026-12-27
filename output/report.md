# tv-live 聚合报告

- 生成时间：2026-12-27 22:52 CST（2026-12-27 14:52 UTC）
- 合并结果：12873 个频道、22908 条线路（其中确认失效 1990 条）
- live.m3u 实际收录：11659 个频道、15539 条线路（剔除确认失效线路，每频道上限 10 条）
- full.m3u 实际收录：12858 个频道、22908 条线路（全部线路，不设每频道上限，含确认失效线路）
- 区域构成：cn 3008 频道；overseas 9865 频道（全部合并在 live.m3u 一份结果里，海外频道以「海外·类别」分组）

## 上游源

| 源 | 区域 | 状态 | 条目 | 贡献频道 | 贡献线路 |
|---|---|---|---|---|---|
| lhw828 | cn | OK | 1292 | 1235 | 1288 |
| jn950-holive | cn | OK | 376 | 341 | 375 |
| jn950-pllive | cn | OK | 1743 | 513 | 1721 |
| supprise | cn | CACHE | 769 | 226 | 764 |
| lightconer | cn | OK | 585 | 107 | 224 |
| zbds | cn | CACHE | 394 | 41 | 53 |
| iptv-org | overseas | OK | 11463 | 9875 | 11423 |
| iyouhun | cn | OK | 7460 | 1247 | 6849 |
| fanmingming-ipv6 | cn | OK | 82 | 71 | 71 |
| guovin-ipv4 | cn | OK | 473 | 96 | 140 |

## 探活

- 探活线路：17052，可播（verified）7682，清单可达 650，失效 1990，未定 6730
- 探活在 aiserver（国内网络）执行；403/超时线路可能在其他网络可播，保留在 live 中排在可播线路之后，只有确认失效（404/410/非流内容）才从 live 剔除、仅留在 full。探活按频道早停：每频道探到足够可播线路即停。

## 订阅文件

- 全部频道（探活版）：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/live.m3u`
- 全部频道（完整版）：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/full.m3u`
- 央视：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/cctv.m3u`
- 卫视：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/satellite.m3u`
- 地方：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/local.m3u`
- 体育：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/sports.m3u`
- 影视：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/movies.m3u`
- 少儿：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/kids.m3u`
- 纪录：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/documentary.m3u`
- 音乐戏曲：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/music.m3u`
- 国际：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/international.m3u`
- 咪咕：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/migu.m3u`
- 4K/8K：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/4k.m3u`
- 春晚轮播：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/gala.m3u`
- 其他：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/other.m3u`
- 海外·新闻：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-news.m3u`
- 海外·体育：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-sports.m3u`
- 海外·影视：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-movies.m3u`
- 海外·少儿：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-kids.m3u`
- 海外·纪录：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-documentary.m3u`
- 海外·音乐戏曲：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-music.m3u`
- 海外·综合：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-general.m3u`
- 海外·娱乐：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-entertainment.m3u`
- 海外·剧集：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-series.m3u`
- 海外·动画：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-animation.m3u`
- 海外·喜剧：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-comedy.m3u`
- 海外·科学：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-science.m3u`
- 海外·生活：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-lifestyle.m3u`
- 海外·财经商业：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-business.m3u`
- 海外·美食：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-cooking.m3u`
- 海外·旅行：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-travel.m3u`
- 海外·天气：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-weather.m3u`
- 海外·教育：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-education.m3u`
- 海外·购物：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-shop.m3u`
- 海外·户外：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-outdoor.m3u`
- 海外·休闲：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-relax.m3u`
- 海外·政务：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-legislative.m3u`
- 海外·家庭：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-family.m3u`
- 海外·其他：`https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/overseas-other.m3u`

完整订阅索引见 index.md；TVBox lives 片段见 tvbox.json。
