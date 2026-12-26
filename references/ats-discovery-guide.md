# Stage 3 Playbook: Target Company Discovery & ATS Probing

This reference guides **Stage 3 (目标公司摸排与 ATS 识别)** of `job-radar`.

## 1. Build a Tiered Target Company List (T1 / T2 / T3)

Do not dump 100 random companies at once. Start with **15–35 companies** grouped by strategic fit:

- **Tier 1 (Core Targets, 6–12 companies)**: Industry leaders or high-growth companies where the user's target function has dedicated teams and clear seniority ladders.
- **Tier 2 (Adjacent / Emerging Targets, 8–15 companies)**: Fast-growing AI, hardware, SaaS, or vertical leaders where the role may be a founding/scaling opportunity (often higher scope, fewer postings).
- **Tier 3 (Benchmark / Optional Targets, 5–10 companies)**: Traditional leaders, secondary cities, or backup options for market calibration.

For each company, collect:
1. Official career site URL (never rely on third-party aggregator scrapes as the primary source of truth).
2. Hiring signal hypothesis (why this company would hire this role right now).
3. ATS type (via `probe-ats`).

## 2. Auto-Probe ATS Types

Run the read-only ATS prober against each official career URL:

```bash
python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats \
  --url "https://example.jobs.feishu.cn/social" \
  --company "ExampleCorp" --tier 1 --add
```

### Supported Built-in Adapters

| Adapter | Platforms / URL Patterns | Required Config Fields | Notes |
| :--- | :--- | :--- | :--- |
| `feishu` | `*.jobs.feishu.cn/*`, `jobs.bytedance.com` | `base`, `path`, `portal_type` (default 6; ByteDance uses `path: "society"`, `url_path: "experienced"`, `portal_type: 2`) | Stops on 429. Configurable `delay`. Alias `atsx`. |
| `beisen` | `*.zhiye.com`, custom Beisen hosts | `base_url` (optional `portal_id`, `fetch_all: true`) | Use `fetch_all: true` if a Beisen tenant ignores `KeyWords`. |
| `meituan` | `zhaopin.meituan.com/web/social` | (none) | Public social hiring, nested page numbers starting at 1. |
| `moka` | `app.mokahr.com/social-recruitment/{org}/{site}` | `entry` or `org_id` + `site_id` | Alias `mokahr`. Only plaintext job lists. Stop at login, CAPTCHA or restricted data. |
| `greenhouse` | `boards.greenhouse.io/{token}` | `board_token` | Official public JSON board API (`?content=true`). |
| `lever` | `jobs.lever.co/{slug}` | `slug` | Official public JSON postings API (`?mode=json`). |
| `ashby` | `jobs.ashbyhq.com/{slug}` | `slug` | Official public posting API. |
| `tencent` | `careers.tencent.com` | (none) | Automatically enriches full `Requirement` via `ByPostId` for direction-relevant titles. |
| `dji` | `careers.dji.com` | (none) | Requires optional `cryptography` package (`pip install cryptography`). |
| `netease` | `hr.163.com` | (none) | Keyword-paginated public API. |
| `jd` | `zhaopin.jd.com` | (none) | Public form API. |
| `xiaomi` | `hr.xiaomi.com` | (none) | Capped pagination (`max_pages_per_kw`, default 3) to avoid slow hangs. |
| `byd` | `job.byd.com` | (none) | Public JSON search API. |
| `deepseek` | `talent.deepseek.com` | (none) | Embedded JSON snapshot parser. |
| `unitree` | `www.unitree.com/cn/position/` | (none) | Static HTML listing (`partial`). |
| `huawei` | `career.huawei.com` | (none) | Legacy `portal5` endpoint (`partial` coverage). |
| `baidu` | `talent.baidu.com` | (none) | Frequently returns `auth-failed` (`no-auth`); never bypass auth. |
| `probe` | Any unconfigured portal (e.g., Workday, custom) | `entry` | Explicitly records `skipped-unconfigured` so reports never conflate "unconfigured" with "no jobs". |

## 3. Compliance & Safety Boundaries

- **Read-only anonymous endpoints only**: Never extract browser cookies, never bypass CAPTCHAs/WAF/login walls, and never submit applications via script.
- **Honest failure states**: If a company returns `auth-failed`, `rate-limited`, `schema-drift`, or `skipped-unconfigured`, keep it explicitly visible in `doctor` and the Markdown report — **never report 0 jobs as "not hiring" when the source failed**.
- **Portal catalog**: Check `references/ats-catalog.json` first; use `init --presets ...` to copy starter configs without redoing discovery.
