# tv-live — 电视直播源聚合

把多个公开直播源（M3U / TVBox TXT / TVBox JSON）聚合成一份频道表：
**同一个频道来自不同源的线路会合并到同一个频道下**，TVBox/影视仓里
显示为一个频道、多条可切换线路。聚合与探活在 aiserver（国内网络）
每 2 小时定时扫描，变化时自动推送到 GitHub，GitHub 只做分发。

## 订阅地址（TVBox / 影视仓直接填）

探活版（只含探活通过的线路，推荐）：

```
https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/live.m3u
```

完整版（全部线路，未过滤）：

```
https://cdn.jsdelivr.net/gh/alvendarthy/tv-live@master/output/full.m3u
```

live 与 full 都包含全部频道（国内 + 海外），区别只在线路是否经过
探活过滤，使用者自选。

全部分类与海外订阅见 [output/index.md](output/index.md)；
TVBox lives 片段见 [output/tvbox.json](output/tvbox.json)；
每次运行的统计见 [output/report.md](output/report.md)。

## 输出结构（output/ 平铺，无子目录）

聚合结果**全部频道（国内 + 海外）合并在同一份清单里**，提供探活版
与完整版两种过滤程度；海外频道不另建目录，而是在清单内以分类分组
呈现：

```
output/
├── live.m3u / live.txt        探活版：只含探活通过的线路
├── full.m3u / full.txt        完整版：全部线路（未过滤）
├── cctv.m3u / satellite.m3u   国内分类清单（探活版，央视、卫视、地方…）
├── overseas-news.m3u 等       海外分类清单（探活版，按类别平铺）
├── tvbox.json                 TVBox lives 片段
├── index.md                   订阅索引
└── report.md / report.json    运行报告
```

live.m3u 内的分组（group-title）：国内频道用 央视/卫视/地方/体育…
海外频道用 海外·新闻/海外·体育/海外·综合…，并带 tvg-country 国家
属性。分组方式可在 config/settings.json 的 `overseas_group_style`
切换：`category`（海外·类别，默认）、`country`（海外·US）、
`country_category`（海外·US·新闻）；后两种还会平铺生成
overseas-<国家码>.m3u 国家清单。新增海外源只需在源注册表里把
`region` 设为 `overseas` 并启用，频道会自动并入同一份 live.m3u。

## 增加一个直播源

编辑 [config/sources.json](config/sources.json)，追加一条：

```json
{
  "id": "my-source",
  "name": "我的源",
  "url": "https://example.com/live.m3u",
  "mirrors": ["https://cdn.example.com/live.m3u"],
  "format": "auto",
  "region": "cn",
  "priority": 30,
  "enabled": true
}
```

- `format`：`m3u` / `txt` / `tvbox_json` / `auto`（自动识别）
- `priority`：越小越优先（同频道多线排序时排前面）
- `mirrors`：主地址失败时依次尝试；全部失败时用上次成功缓存（`.cache/`），
  仍失败则跳过该源并在报告中标记，不影响其他源
- 可选 `group_map`：把该源的分组名映射到标准类别（见 config/categories.json）

频道合并规则在 `aggregator/normalize.py`：先查
[config/channels.json](config/channels.json) 的别名表，再走规则映射
（CCTV 编号/套数、卫视名、4K 变体独立成频道），最后未匹配的按清洗后的
名字自成频道并按源分组归类。发现某个频道没合并对，往 channels.json
对应频道的 `aliases` 里加一条即可。

## 增加海外源

1. 在 sources.json 加源，`region` 设为 `overseas`（iptv-org 已默认
   启用；Free-TV 预置为 `enabled: false`，需要时改成 true）。
   海外频道会并入同一份 live/full，按「海外·类别」分组，不产生子目录。
2. 海外频道建议在 channels.json 登记 `country`（ISO 国家码）和
   `language`；M3U 里的 `tvg-country` / `tvg-language` 也会被读取，
   iptv-org 的 tvg-id（如 `2MMonde.ma@HD`）会自动解析国家并合并
   SD/HD 变体。
3. 海外 EPG/台标在 config/settings.json 的 `regions.overseas` 里配置。

## 定时扫描（aiserver）

生产扫描在 aiserver 上运行：Muse 定时任务每 2 小时经 SSH 执行
`scripts/scan_and_push.py`——拉取最新代码、聚合全部源、在国内网络
探活、生成 live/full，有变化才 commit 并 push 到 GitHub，无变化
不产生提交。脚本输出 JSON 摘要（含预排版通知文本），有变化或失败
时才在聊天里报告。扫描在 aiserver 的 muse 账号下运行，推送使用
该账号的仓库 deploy key（`~/.ssh/tv-live-deploy`，经 7890 代理）。

## 本地运行

```bash
python3 merge_sources.py --fetch --out output                 # 只聚合
python3 merge_sources.py --fetch --probe --out output         # 聚合 + 探活
python3 merge_sources.py --fetch --probe --probe-cap 500      # 探活上限（核心频道优先）
python3 merge_sources.py --fetch --only overseas              # 只跑海外
python3 merge_sources.py --source lhw828 --source zbds        # 只跑指定源
python3 -m unittest discover -s tests -v                      # 单元测试
```

探活判定：m3u8 清单可拉取且首个 TS 分片可读 = `verified`，清单可达
但分片未确认 = `manifest_ok`；404/410/非流内容 = `dead`（确认失效，
只留在 full）；403/超时/非 HTTP 协议（rtmp/mitv/rtp）= `unknown`
（可能在其他网络可播，保留在 live 中排在可播线路之后）。探活按频道
早停：每频道探到 3 条可播线路即停（settings.probe_target_lines）。

探活在 aiserver 的国内网络执行，与电视端网络条件一致；GitHub
Actions 的海外出口探活结果会系统性偏差（运营商专线探不到、海外
地区限制频道探得过），因此 Actions 只保留手动触发作为兜底。

## 结构

```
aggregator/          聚合引擎（纯标准库，Python 3.12+）
├── fetch.py         拉取上游（镜像回退 + 上次成功缓存）
├── parse.py         M3U / TXT / TVBox JSON 解析
├── normalize.py     频道名清洗、别名与规则合并
├── probe.py         线路探活（清单 + 首分片校验）
├── emit.py          平铺输出 M3U/TXT/TVBox JSON/报告（海外频道在清单内分类）
└── pipeline.py      流水线编排
config/
├── sources.json     源注册表（加源改这里）
├── channels.json    规范频道与别名表
├── categories.json  类别体系与分组映射
└── settings.json    仓库/CDN/EPG/台标/探活参数
tests/               单元测试
scripts/scan_and_push.py  aiserver 定时扫描入口（聚合+探活+有变化才推送）
.github/workflows/   手动兜底（海外出口探活，结果可能偏差）
```

所有上游线路均来自公开仓库，仅供个人学习测试，请勿商用；
线路可用性归原作者与运营商，失效线路会在探活中自动剔除。
