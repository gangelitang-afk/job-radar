---
name: job-radar
description: >-
  End-to-end job opportunity discovery and ranking workflow starting from the user's resume:
  (1) deconstruct resume into verifiable career assets and boundaries, (2) model dual-axis
  Willingness x Win-Probability (Fit) quadrants, (3) map tiered target companies and auto-probe
  official career ATS portals, and (4) fetch public official job postings into SQLite with
  company-level boilerplate stripping, typed health diagnostics (doctor), AI semantic review,
  and Four-Quadrant Markdown + interactive HTML reports. Use whenever the user wants to find
  matching jobs from their resume, map target companies, build a recurring job radar, scrape
  official career portals, or evaluate job fit/willingness objectively.
---

# Job Opportunity Radar (`job-radar`)

A reusable, config-driven 4-stage job research workflow that turns a candidate's resume into a live, noise-stripped, dual-axis (**Willingness × Win-Probability**) opportunity radar backed by SQLite incremental tracking.

> **Hard Safety & Integrity Boundaries**
> - **Read-only public official portals only**: Never extract login cookies, bypass CAPTCHAs/WAF/auth walls, or auto-submit applications.
> - **Zero fabrication**: Never invent unverified skills, languages, degrees, or headcount. Missing evidence is explicitly flagged in `gaps` / `questions`.
> - **Honest source health**: Never equate a failed, rate-limited, or unconfigured source with "zero openings".

---

## Core 4-Stage Workflow

All project-specific state lives in a workspace data folder (default `./job_radar_data/`, outside the skill directory) so the skill itself stays 100% generic across roles and users.

### Stage 1: Resume Deconstruction & Canonical Profile (`profile.json`)
1. Read the user's resume (PDF / DOCX / Markdown) and ask clarifying questions only on critical ambiguities (target role family, preferred cities or city-agnostic, target seniority, explicit deal-breakers).
2. Extract verifiable career assets:
   - **Canonical timeline & years of experience** (background-check safe titles and dates).
   - **Core domain / category evidence** (`fit_rules.domain_groups`).
   - **Transferable capabilities** (`fit_rules.capability_groups`, 3–5 concrete capability pillars).
   - **Hard gap triggers** (`fit_rules.gap_triggers`: vertical/tech/language hurdles not evidenced in the resume so rule pre-screening flags them instead of blindly scoring high).
   - **Explicit boundaries** (`candidate.boundaries`: passed verbatim to Stage 4 AI semantic review).
3. Initialize the workspace and write `profile.json` (refer to [examples/profile.example.json](./examples/profile.example.json)):
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data init
   ```

### Stage 2: Dual-Axis Matching Model (Willingness × Win-Probability)
Configure `profile.json` so **Willingness** and **Win-Probability (Resume Fit)** stay strictly decoupled (never blended into a single opaque score). Read [references/scoring-and-judge-rubric.md](./references/scoring-and-judge-rubric.md) for the full rubric.
- **Willingness (0–100)**: Company Tier + Role Direction + Seniority/Leadership signal + optional Location / Language preference penalties.
- **Win-Probability / Fit (0–100, on boilerplate-stripped JD)**: Domain evidence (30) + Transferable capabilities (40) + Dynamic years-of-experience check (15) + Hard gap/qualification check (15).
- **Four Quadrants** (configurable thresholds, default `75 / 75`):
  - `Q1 主攻`: High Willingness × High Fit → Prioritize immediately
  - `Q2 冲刺`: High Willingness × Explicit Gap → Assess bridgeability before applying
  - `Q3 保底`: Moderate Willingness × High Fit → Calibration / safety floor
  - `Q4 观察/淘汰`: Low on both → Mute via `dismiss`

### Stage 3: Target Company Mapping & ATS Probing (`companies.json`)
Read [references/ats-discovery-guide.md](./references/ats-discovery-guide.md) and [references/ats-catalog.json](./references/ats-catalog.json).
1. Propose a tiered target company list (**T1 Core / T2 Adjacent & High-Growth / T3 Benchmark**, typically 15–35 companies) tailored to the user's domain and get user confirmation.
2. Seed known companies from the built-in catalog:
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data init --presets 字节跳动 腾讯 大疆 网易 DeepSeek
   ```
3. For any additional company, auto-probe its official career URL to detect Greenhouse, Lever, Ashby, Feishu/ATSX, Beisen, MokaHR, Meituan, or other direct portals and append to `companies.json`:
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data probe-ats \
     --url "https://boards.greenhouse.io/acme" --company "Acme" --tier 1 --add
   ```
   Unrecognized or auth-gated portals remain explicitly registered as `adapter: "probe"` (`skipped-unconfigured`) so coverage gaps stay transparent.

### Stage 4: Read-Only Fetch, Boilerplate Denoising, AI Judge & Reports
Run the 3-leg human-AI loop:

1. **Fetch & Health Check (Leg 1)**:
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data fetch --workers 6
   python scripts/job_radar_cli.py --data-dir ./job_radar_data doctor
   ```
   - Inspect `doctor` output: distinguish `ok`, `no-results`, `partial`, `rate-limited`, `auth-failed`, `schema-drift`, and `skipped-unconfigured`.
   - Respect access controls. After any rate limit expires, recheck transient failures with `--only <company> --workers 1`.
2. **Export Boilerplate-Stripped Nominations & Run Host-AI Semantic Judge (Leg 2)**:
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data nominate --limit 35 --unreviewed
   ```
   - Read `./job_radar_data/nominations.json` (company-wide boilerplate sentences repeated across ≥3 roles are already stripped).
   - Score each nominated role strictly against `candidate_context` and [references/scoring-and-judge-rubric.md](./references/scoring-and-judge-rubric.md), outputting structured judgments keyed by `company::source_job_id` to `./job_radar_data/judgments.json`.
   - Import judgments into SQLite:
     ```bash
     python scripts/job_radar_cli.py --data-dir ./job_radar_data apply-judgments
     ```
3. **Render Deliverables & Maintain Lifecycle (Leg 3)**:
   ```bash
   python scripts/job_radar_cli.py --data-dir ./job_radar_data report
   ```
   Produces inside `--data-dir`:
   - `job_radar_report_YYYY-MM-DD.md` — Delta summary, Four-Quadrant tables, company hiring signals, and Doctor table.
   - `job_radar_dashboard.html` — Self-contained zero-CDN interactive scatter & filter dashboard.
   - `pipeline_tracker.json` — Local-only application follow-up ledger (preserves user edits across runs).
   - Optional helpers:
     - Full-text search: `python scripts/job_radar_cli.py --data-dir ./job_radar_data search "keyword"`
     - Mute noise permanently: `python scripts/job_radar_cli.py --data-dir ./job_radar_data dismiss "Company::JobID" --reason "too junior"`

---

## Verification Checklist
Before finishing a run, confirm:
1. `profile.json` reflects only verified resume facts and explicit user preferences.
2. `doctor` reports clear typed states for every company in `companies.json` (no silent failures).
3. Top candidates in `nominations.json` have been semantically judged and saved via `apply-judgments` (not left purely on heuristic rules).
4. Both `job_radar_report_YYYY-MM-DD.md` and `job_radar_dashboard.html` rendered cleanly without errors.
