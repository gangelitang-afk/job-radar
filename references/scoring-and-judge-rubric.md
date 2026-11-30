# Stage 2 & Stage 4 Rubric: Dual-Axis Matching & AI Semantic Judge

This reference governs **Stage 2 (意愿 × 成功可能性建模)** and **Stage 4 (AI 深度语义复核)**.

## 1. Why Dual-Axis Instead of One Composite Score?

A single blended score hides critical decision differences:
- A dream company/level role with a specific skill gap (`Willingness 90 / Fit 62`) needs a **targeted stretch strategy** (referral, case prep, gap mitigation).
- A safe role with junior scope (`Willingness 55 / Fit 90`) is a **backup / calibration option**, not a top priority.

Always keep two independent 0–100 scores and map every reviewed role into **Four Quadrants** (default threshold: `75 / 75`):

| Quadrant | Condition | Meaning | Recommended Action |
| :--- | :--- | :--- | :--- |
| **Q1 主攻 (`Q1_priority`)** | `Willingness >= 75` AND `Fit >= 75` | High desire + high realistic win probability | Prioritize tailoring, referrals, and direct application |
| **Q2 冲刺 (`Q2_stretch`)** | `Willingness >= 75` AND `Fit < 75` | High desire + explicit transferable/hard-skill gap | Decide whether gap is bridgeable; prepare targeted story or skip |
| **Q3 保底 (`Q3_backup`)** | `Willingness < 75` AND `Fit >= 75` | High win probability + lower tier/scope/location appeal | Use for market calibration, interview warmup, or safe floor |
| **Q4 观察/淘汰 (`Q4_low`)** | `Willingness < 75` AND `Fit < 75` | Low alignment on both axes | Dismiss via `dismiss` so future runs stay clean |

## 2. Rule-Based Pre-Screening Caps (Leg 1)

Rule scoring in `radar_core/scoring.py` is **explainable pre-screening**, NOT final judgment:
- Runs strictly on **boilerplate-stripped** JD text (sentences repeated across >= 3 distinct roles in the same company are removed so corporate buzzwords never inflate execution roles).
- Capped at `rule_willingness <= 84` and `rule_fit <= 88` so unreviewed heuristic hits never blindly leapfrog verified semantic judgments.

## 3. Host-AI Semantic Review Protocol (Leg 2)

After running `nominate --limit 35 --unreviewed`, read `nominations.json` and review each candidate against `candidate_context` (resume evidence + explicit boundaries).

### Strict Evidence & Anti-Fabrication Rules
1. **Quote facts, never invent qualifications**: If the candidate's resume has no verified proof of a hard requirement (e.g., fluent English, specific chip/GPU sourcing, Kubernetes production scale, CPA license), penalize `resume_fit` honestly and list it in `gaps` + `questions`.
2. **Distinguish "must-have" vs "nice-to-have"**: Keyword rules cannot tell negation or priority apart; semantic review MUST check whether a gap is mandatory or optional.
3. **Check true scope vs inflated title**: A "Manager / 经理" title requiring 2–3 years of experience and zero direct reports in a support sub-unit is likely a mid-level IC role — flag potential level/scope mismatch honestly.
4. **Never conflate missing JD details with fit**: If `unique_desc` + `unique_req` are too brief or missing, keep `resume_fit` conservative and add "核实完整岗位职责与汇报线" to `questions`.
5. **Key strictly by `job_key` (`company::source_job_id`)**: Never key judgments by job title alone (different companies share identical titles).

### Required JSON Schema for `judgments.json`

Write a JSON array (or `{"judgments": [...]}`) and import via `apply-judgments`:

```json
[
  {
    "job_key": "CompanyA::123456",
    "willingness": 86,
    "resume_fit": 84,
    "verdict": "优先主攻",
    "tier": "Q1",
    "summary": "1-2 sentences explaining why this role matches and the sharpest entry angle.",
    "strengths": [
      "Direct evidence from resume matching core JD responsibility #1",
      "Direct evidence matching responsibility #2"
    ],
    "gaps": [
      "Specific unverified or weaker requirement from JD"
    ],
    "questions": [
      "Concrete question to ask HR or Hiring Manager in Round 1 (e.g., level band, team size, reporting line)"
    ],
    "language_verdict": "未要求英语 / 加分项 / 明确要求英语工作语言",
    "leadership_signal": "明确带团队 / 独立负责跨部门项目(IC) / 未披露",
    "judged_by": "host_ai"
  }
]
```
