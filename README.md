[简体中文](./README.md) · [English](./README.md#english-overview) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [Português (Brasil)](./README.pt-BR.md) · [Español](./README.es.md)

# job-radar · AI 求职机会雷达（Agent Skill + 通用 CLI）

[![License: MIT](https://img.shields.io/badge/License-MIT-1f6f5b.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-2563eb.svg)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-Stdlib%20Only-16a34a.svg)](#环境要求)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-b45309.svg)](./SKILL.md)
[![Live Showcase](https://img.shields.io/badge/Lab%20Page-booe.xyz%2Fjob--radar-8f3326.svg)](https://booe.xyz/job-radar.html)

> **从你的简历出发，走完「履历解构 → 意愿×胜率四象限建模 → 目标公司与 ATS 侦察 → 官网只读爬取、JD 样板句去噪、SQLite 增量巡检与 AI 语义复核」完整 4 步闭环。**
>
> *An open-source, config-driven Agent Skill & zero-dependency Python CLI that turns any candidate's resume into a recurring, boilerplate-stripped, dual-axis (**Willingness × Win-Probability**) job opportunity radar.*

中文主说明 ｜ [在线实验页介绍（booe.xyz/job-radar.html）](https://booe.xyz/job-radar.html) ｜ [Agent 规范（SKILL.md）](./SKILL.md) ｜ [ATS 侦察手册](./references/ats-discovery-guide.md) ｜ [双维打分与 AI 裁判细则](./references/scoring-and-judge-rubric.md)

---

## 为什么做 `job-radar`？

常见的求职爬虫和 AI 选岗脚本通常会踩 4 个坑：
1. **单总分黑盒**：把“很想去但缺核心经历”和“稳拿但职级偏低”混成一个分数，无法指导行动优先级。
2. **公司套话虚抬分数**：同一家公司的所有 JD 都挂着“AI 赋能、数字化转型、全球视野”，普通关键词打分很容易把初级执行岗抬到高位。
3. **静默失败冒充零岗位**：某家官网限流（429）、需要登录态或接口改版，脚本返回 0 条，误以为“该公司没招人”。
4. **无状态重复刷屏**：每次跑完都要把上周看过的几百个旧岗位重新看一遍，看不出真正新增和下架的线索。

`job-radar` 把这套在真实求职实战中跑通的工程方案完全**去硬编码、配置化**，沉淀成一个所有行业与岗位都能复用的通用 Skill。

---

## 核心 4 阶段工作流

```text
Stage 1 · 履历解构与边界建档
  读取简历 (PDF/DOCX/MD) ──▶ 拆出背调安全时间线、核心领域、可迁移能力、硬门槛触发器、红线边界
                          ──▶ 输出 workspace/profile.json

Stage 2 · 意愿度 × 胜率（成功可能性）双维建模
  独立双轴 (0-100) ──▶ Q1 主攻（高意愿×高胜率） / Q2 冲刺（高意愿×有缺口）
                   ──▶ Q3 保底（中低意愿×高胜率） / Q4 观察与淘汰

Stage 3 · 目标公司分层摸排 & ATS 自动识别
  T1 / T2 / T3 分层清单 ──▶ 内置预置库 init --presets + probe-ats 自动识别官网招聘系统
                        ──▶ 输出 workspace/companies.json

Stage 4 · 官网只读抓取 → 去噪 → 增量追踪 → AI 语义复核
  fetch (匿名只读) ──▶ SQLite WAL+FTS5 (first_seen / changed / missing / dismissed)
                   ──▶ 同公司 JD 样板句去噪 (剥离跨 ≥3 岗重复套话)
                   ──▶ doctor 类型化健康诊断 (11 种显式状态)
                   ──▶ nominate 导出高潜去噪包 ──▶ 宿主 AI 逐条语义研判 (judgments.json)
                   ──▶ report 输出：四象限 Markdown 报告 + 零 CDN 交互看板 HTML + 本地跟进台账
```

---

## 产出物一览

运行 `report` 后，会在你的本地工作目录（如 `./job_radar_data/`）生成 3 份核心交付物：

1. **四象限增量研判报告（`job_radar_report_YYYY-MM-DD.md`）**
   - 本轮增量变化（新增 / 内容变更 / 疑似下架待核）
   - Q1 主攻清单 / Q2 冲刺观察 / Q3 保底试水 / Q4 已复核排除（含优势、明确缺口与一面反问建议）
   - 公司级招聘信号聚类（成组扩编 vs 稀缺高阶负责人）
   - 全量目标公司 `Doctor` 健康诊断表
2. **零 CDN 交互式雷达看板（`job_radar_dashboard.html`）**
   - 单文件离线可开，零外部 CDN 依赖
   - 内置纯 SVG 意愿度 × 胜率四象限散点图、公司/象限/已复核筛选、全文关键词检索、点击展开去噪 JD 与缺口详情、Doctor 健康面板
3. **本地投递跟进台账（`pipeline_tracker.json`）**
   - 自动收录 Q1 主攻岗位，且跨轮增量更新时**绝不覆盖**你手写的内推线索、面试反馈和推进阶段

---

## 安装方式

### 方式一：作为 Antigravity 全局 Skill 安装（推荐）
将本仓库克隆或复制到全局技能目录：

```bash
# macOS / Linux
git clone https://github.com/gangelitang-afk/job-radar.git ~/.gemini/config/skills/job-radar

# Windows (PowerShell)
git clone https://github.com/gangelitang-afk/job-radar.git "$env:USERPROFILE\.gemini\config\skills\job-radar"
```

安装后新开对话，直接把你的简历发给 Agent 说：
> “用 `job-radar` 帮我从简历开始，建一个意愿×胜率匹配模型，摸排目标公司并抓取在招岗位。”

### 方式二：作为工作区级 Skill（兼容 Antigravity / Claude Code / Codex 等支持 `SKILL.md` 的 Agent）
```bash
git clone https://github.com/gangelitang-afk/job-radar.git .agents/skills/job-radar
```

### 方式三：纯本地 Python CLI 直接使用（无需任何 Agent）
```bash
git clone https://github.com/gangelitang-afk/job-radar.git
cd job-radar
```

### 环境要求
- **Python 3.10+**，核心流程 100% 依赖标准库（`urllib`、`sqlite3`、`json`、`re`、`concurrent.futures`），零第三方包即可运行。
- 可选依赖：`pip install cryptography`（仅当你需要抓取大疆加密公开接口时需要；未安装时会自动降级报错，不影响其他公司）。

---

## 5 分钟快速上手（CLI 全命令）

所有个人配置、数据库和报告都存放在 `--data-dir`（默认 `./job_radar_data`）中，与 Skill 代码完全隔离：

```bash
# 1. 初始化工作目录（可从内置 ats-catalog.json 直接拉取预置公司）
python scripts/job_radar_cli.py --data-dir ./job_radar_data init \
  --presets 字节跳动 腾讯 网易 DeepSeek Anthropic

# 2. 按你的真实简历编辑 ./job_radar_data/profile.json（或让 AI Agent 根据简历自动生成）

# 3. 摸排新公司：自动探测官网 ATS 类型并一键追加到 companies.json
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats \
  --url "https://boards.greenhouse.io/stripe" --company "Stripe" --tier 1 --add

# 4. 并发只读抓取官网最新岗位，写入 SQLite 增量库
python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 6

# 5. 查看所有目标公司的类型化来源健康体检（Doctor）
python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor

# 6. 导出已剥离公司样板句的高潜候选包（供 AI 深度语义复核）
python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed

# 7. AI 按标准 Schema 写出 ./job_radar_data/judgments.json 后，导入并生成全部报告与交互看板
python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
python scripts/job_radar_cli.py --data-dir ./job_radar_data report

# 8. 常用辅助：本地 FTS5 全文搜索 / 永久静音不合适岗位
python scripts/job_radar_cli.py --data-dir ./job_radar_data search "供应链"
python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "字节跳动::123456" --reason "职级偏低"
```

---

## 配置文件速查

### `profile.json`（完整示例见 [examples/profile.example.json](./examples/profile.example.json)）
| 字段 | 作用 |
| :--- | :--- |
| `candidate` | 候选人方向、标称年限、履历摘要及**红线边界**（原样传给 AI 复核，防止编造经历） |
| `search_keywords` | 发送给官网搜索接口的精炼关键词（建议 3–6 个，防限流） |
| `title_rules` | `positive_terms`（方向命中）、`hard_exclude_terms`（校招/研发/销售等硬排除）、`adjacent_terms`、`senior/mid/lower_terms` |
| `willingness_rules` | T1/T2/T3 公司分、意向城市与错配扣分（留空即城市不限）、硬性语言要求扣分 |
| `fit_rules` | `domain_groups`（核心细分领域）、`capability_groups`（可迁移能力组）、`gap_triggers`（未证实硬门槛自动降分与封顶） |
| `quadrant_thresholds` | 四象限切分阈值（默认 `willingness_high: 75`、`fit_high: 75`） |
| `signal_buckets` | 自定义公司级招聘信号聚类桶（统计同公司某方向放岗数量） |

### `companies.json`（完整示例见 [examples/companies.example.json](./examples/companies.example.json)）
按公司名映射到 `{ "tier": 1|2|3, "entry": "官网链接", "adapter": "适配器名", ... }`，支持直接由 `init --presets` 和 `probe-ats --add` 自动维护。

---

## 已内置的官方只读 ATS 适配器

| 类别 | 适配器标识 | 适用站点 / 典型公司 | 特性说明 |
| :--- | :--- | :--- | :--- |
| **海外通用 ATS** | `greenhouse` | `boards.greenhouse.io/{token}`（Anthropic, Stripe 等） | 官方公开 JSON API（`?content=true`） |
| **海外通用 ATS** | `lever` | `jobs.lever.co/{slug}` | 官方公开 JSON API（`?mode=json`） |
| **海外通用 ATS** | `ashby` | `jobs.ashbyhq.com/{slug}`（OpenAI 等） | 官方公开 Posting API |
| **国内通用 ATS** | `feishu` | `*.jobs.feishu.cn`、`jobs.bytedance.com`（字节、影石、MiniMax、零一万物、智元等） | 匿名会话 CSRF、可配延时、遇 429 停止 |
| **国内通用 ATS** | `beisen` | `*.zhiye.com` 及北森定制域名 | 支持 `PortalId` 自动提取与 `fetch_all` 全量兜底 |
| **国内通用 ATS** | `moka` / `mokahr` | `app.mokahr.com/social-recruitment/{org}/{site}` | 公开明文列表，支持 SHEIN、宁德时代等站点配置，受限时停止 |
| **国内大厂直连** | `meituan` | 美团公开社招 | 按关键词分页、部门及多城市解析 |
| **国内大厂直连** | `tencent` | 腾讯社招官网 | 列表搜索 + 方向相关岗自动补抓完整任职要求 |
| **国内大厂直连** | `dji` | 大疆社招官网 | 公开接口（可选安装 `cryptography`） |
| **国内大厂直连** | `netease` / `jd` / `xiaomi` / `byd` / `deepseek` / `unitree` / `huawei` / `baidu` | 对应公司官网公开接口 | 完整分页/限流保护；需登录态的接口显式标为 `auth-failed` |
| **兜底追踪** | `probe` | 暂未接入解析器的官网（如未识别站点 / Workday） | 显式标记 `skipped-unconfigured`，绝不混淆为零岗位 |

---

### 分页与覆盖范围

- 可用 `init --presets 美团 小鹏汽车 追觅 SHEIN 宁德时代` 创建起步清单。预置记录的是公开入口，实际能否匿名访问以 `doctor` 为准。蔚来预置仅覆盖校招。理想汽车社招保留为 `probe`，确认公开 ATSX 地址后再运行 `probe-ats --add`。
- 飞书（别名 `atsx`）、北森、美团和 MokaHR 支持 `max_pages_per_kw`（1–100，北森默认 20，其他默认 6）与 `delay`（秒，默认 0.3）。没有关键词时查询一次空关键词并按上限翻页。搜索词会发送给对应官网。遇到重复页、数据不全或中断时，已取得的岗位仍可用，`partial` 不触发下架推断。
- `probe-ats --offline` 仅按 URL 识别，适合本地检查配置。确认清单后再用 `fetch` 联网。样板句剥离要求同公司至少 4 个不同的岗位与部门组合，句子须在其中至少 3 组重复。
- `apply-judgments` 仅在已有复核文件时运行。也可以在复核前直接运行 `report` 查看初筛结果。

### 离线测试

```sh
python -m pip install pytest
python -m pytest -q tests
```

## 隐私、合规与安全边界

- **严格只读公开接口**：本工具只访问企业官方公开招聘页/公开 JSON 接口，**绝不读取浏览器登录 Cookie、绝不绕过验证码/滑块/登录墙、绝不执行自动投递**。
- **个人数据默认不入库**：`.gitignore` 已默认屏蔽 `job_radar_data/`、`*.db`、`profile.json`、`pipeline_tracker.json`、`*.pdf` 等所有个人敏感文件，请勿将自己的简历或求职进度提交到公开仓库。
- **规则初筛 ≠ 最终录用概率**：规则分仅用于去噪排序和提名，所有核心结论均需经过完整 JD 的语义复核并在面试中人工核实。

---

## 仓库结构

```text
job-radar/
├── SKILL.md                          # Agent Skill 主指令（4 阶段 SOP）
├── README.md                         # 项目完整说明文档
├── LICENSE                           # MIT License
├── .gitignore                        # 隔离个人数据与本地数据库
├── scripts/
│   ├── job_radar_cli.py              # 统一配置驱动 CLI 入口
│   └── radar_core/
│       ├── config.py                 # profile.json / companies.json 校验与加载
│       ├── probe.py                  # Stage 3 ATS 自动探测引擎
│       ├── adapters.py               # 15+ 中英文公开只读官方 ATS 适配器
│       ├── boilerplate.py            # 同公司 JD 样板句去噪器
│       ├── scoring.py                # 意愿×胜率双维模型、四象限与公司招聘信号
│       ├── health.py                 # 11 种类型化来源健康状态机
│       ├── store.py                  # SQLite WAL + FTS5 增量生命周期存储
│       └── render.py                 # 提名包、Markdown 四象限报告与零 CDN HTML 看板
├── references/
│   ├── ats-catalog.json              # 公开招聘入口预置清单
│   ├── ats-discovery-guide.md        # 目标公司摸排与 ATS 识别指南
│   └── scoring-and-judge-rubric.md   # 双维打分规则与 AI 语义裁判 Schema
└── examples/
    ├── profile.example.json          # 脱敏候选人配置示例
    └── companies.example.json        # 起步目标公司配置示例
```

---

## English Overview

**`job-radar`** is a zero-dependency Python CLI and `SKILL.md` Agent Skill for structured job search:
1. **Deconstruct your resume** into verifiable assets, seniority bounds, and explicit anti-fabrication boundaries (`profile.json`).
2. **Score on two independent axes** — **Willingness (0–100)** × **Win-Probability / Fit (0–100)** — mapped into Four Quadrants (`Q1 Priority`, `Q2 Stretch`, `Q3 Backup`, `Q4 Low`).
3. **Map & auto-probe target companies** (`probe-ats`) across Greenhouse, Lever, Ashby, Feishu/ATSX, Beisen, MokaHR, Meituan, and other CN official portals (`companies.json`).
4. **Fetch read-only public listings into SQLite (WAL + FTS5)** with automatic company-level JD boilerplate stripping, typed `doctor` health diagnostics, host-AI semantic review (`judgments.json`), Four-Quadrant Markdown reports, and a zero-CDN interactive HTML dashboard.

Licensed under [MIT](./LICENSE).
