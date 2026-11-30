"""Config-driven dual-axis scoring (Willingness x Win-Probability/Fit) & hiring signals."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from .boilerplate import shared_sentence_counts, strip_boilerplate

MODEL_VERSION = "2.1-generic"

_ENG_RE = re.compile(r"[^。；;\n]{0,24}(?:英语|英文|English)[^。；;\n]{0,36}", re.I)
_ENG_HARD_RE = re.compile(
    r"(?:英语|英文|English).{0,16}(?:办公语言|工作语言|流利|商务谈判|熟练沟通|口语流利|fluent|native|working language)",
    re.I,
)
_YEARS_RE = re.compile(r"(\d+)\s*(?:年(?:以上|及以上|\+)|(?:\+|\s*\+\s*)?\s*years?)", re.I)
_LEAD_RE = re.compile(
    r"组建.{0,6}团队|带领.{0,6}团队|团队管理|团队建设|人才培养|管理.{0,4}团队|下属|向.{0,4}(?:VP|总监|副总裁)汇报|"
    r"\b(?:manage|lead|build)\s+(?:a\s+)?team\b|\bdirect reports\b|\bpeople management\b",
    re.I,
)

QUADRANT_LABELS = {
    "Q1_priority": "Q1 主攻（高意愿×高胜率）",
    "Q2_stretch": "Q2 冲刺（高意愿×有缺口）",
    "Q3_backup": "Q3 保底（中低意愿×高胜率）",
    "Q4_low": "Q4 观察/淘汰",
}


def hits(text: str, terms: tuple[str, ...] | list[str]) -> list[str]:
    low = str(text or "").lower()
    return [t for t in terms if t and t.lower() in low]


def is_direction_relevant(title: str, profile: dict[str, Any]) -> bool:
    pos = (profile.get("title_rules") or {}).get("positive_terms") or []
    return bool(hits(title, pos)) if pos else True


def is_hard_excluded(title: str, profile: dict[str, Any]) -> bool:
    tr = profile.get("title_rules") or {}
    ex = tr.get("hard_exclude_terms") or []
    return bool(hits(title, ex))


def extract_language(text: str) -> tuple[str, bool]:
    snippets = [m.strip() for m in _ENG_RE.findall(text or "")]
    if not snippets:
        return "未披露，待核实", False
    hard = bool(_ENG_HARD_RE.search(text or ""))
    joined = " / ".join(dict.fromkeys(snippets[:2]))
    return joined, hard


def classify_quadrant(willingness: int, resume_fit: int, profile: dict[str, Any]) -> str:
    qt = profile.get("quadrant_thresholds") or {}
    w_hi = int(qt.get("willingness_high", 75))
    f_hi = int(qt.get("fit_high", 75))
    if willingness >= w_hi and resume_fit >= f_hi:
        return "Q1_priority"
    if willingness >= w_hi and resume_fit < f_hi:
        return "Q2_stretch"
    if willingness < w_hi and resume_fit >= f_hi:
        return "Q3_backup"
    return "Q4_low"


def score_all_jobs(
    jobs: list[dict[str, Any]],
    judgments: dict[str, dict[str, Any]],
    profile: dict[str, Any],
    companies: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Strip company-level boilerplate, score every job on Willingness x Fit,
    merge externalized AI/human judgments, and compute company-level hiring signals."""
    tr = profile.get("title_rules") or {}
    wr = profile.get("willingness_rules") or {}
    fr = profile.get("fit_rules") or {}
    cand = profile.get("candidate") or {}

    pos_terms = tr.get("positive_terms") or []
    adj_terms = tr.get("adjacent_terms") or []
    adj_exceptions = tr.get("adjacent_exceptions") or []
    senior_terms = tr.get("senior_terms") or []
    mid_terms = tr.get("mid_terms") or []
    lower_terms = tr.get("lower_terms") or []

    tier_scores = wr.get("tier_scores") or {"1": 20, "2": 17, "3": 13}
    pref_locs = [str(x).strip() for x in (wr.get("preferred_locations") or []) if str(x).strip()]
    loc_penalty = int(wr.get("location_mismatch_penalty", 0))
    lang_penalty = int(wr.get("language_hard_penalty", 0))

    domain_groups = fr.get("domain_groups") or []
    cap_groups = fr.get("capability_groups") or []
    gap_triggers = fr.get("gap_triggers") or []
    short_jd_min = int(fr.get("short_jd_min_chars", 120))
    cand_years = int(cand.get("years_experience", 6))

    # Group jobs by company for boilerplate detection
    by_company: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for j in jobs:
        by_company[j["company"]].append(j)

    company_bp: dict[str, tuple[Counter[str], int]] = {}
    for comp, cjobs in by_company.items():
        roles = [
            (j["title"], j.get("department") or "", f"{j.get('description') or ''}\n{j.get('requirement') or ''}")
            for j in cjobs
        ]
        groups = {(r[0].lower(), r[1].lower()) for r in roles}
        company_bp[comp] = (shared_sentence_counts(roles), len(groups))

    scored: list[dict[str, Any]] = []
    for j in jobs:
        comp = j["company"]
        title = j["title"]
        desc_raw = j.get("description") or ""
        req_raw = j.get("requirement") or ""
        shared_counts, total_groups = company_bp[comp]
        unique_desc, drop_d = strip_boilerplate(desc_raw, shared_counts, total_groups)
        unique_req, drop_r = strip_boilerplate(req_raw, shared_counts, total_groups)
        unique_text = f"{title}\n{unique_desc}\n{unique_req}".strip()
        full_text = f"{title}\n{desc_raw}\n{req_raw}".strip()

        pos_hits = hits(title, pos_terms) if pos_terms else [title]
        hard_ex = is_hard_excluded(title, profile)
        adj_hits = [
            t for t in hits(title, adj_terms)
            if not any(exc.lower() in title.lower() for exc in adj_exceptions)
        ]
        related = bool(pos_hits) and not hard_ex

        # --- Axis 1: Willingness (0-100) ---
        tier = str((companies.get(comp) or {}).get("tier", 3))
        comp_score = int(tier_scores.get(tier, tier_scores.get("3", 13)))
        role_score = 40 if (pos_hits and not adj_hits and not hard_ex) else 15 if (pos_hits and not hard_ex) else 0

        sen_hits = hits(title, senior_terms)
        low_hits = hits(title, lower_terms)
        mid_hits = hits(title, mid_terms)
        lead_in_jd = bool(_LEAD_RE.search(unique_text))

        if low_hits and not sen_hits:
            level_score = 5
            level_note = "偏执行/初中级，与目标层级有落差"
        elif sen_hits:
            level_score = 40
            level_note = "标题符合高阶/负责人层级，内部职级待核实"
        elif mid_hits:
            level_score = 32 if lead_in_jd else 26
            level_note = "资深/经理级且正文提及带队或团队建设" if lead_in_jd else "资深/经理级，需核实管理跨度与内部职级"
        else:
            level_score = 18 if lead_in_jd else 14
            level_note = "未披露目标层级"

        lang_text, lang_hard = extract_language(full_text)
        willingness = comp_score + role_score + level_score

        locs = j.get("locations") or []
        loc_str = " ".join(locs)
        if pref_locs and locs and loc_penalty > 0:
            if not any(pl.lower() in loc_str.lower() for pl in pref_locs):
                willingness = max(0, willingness - loc_penalty)

        if lang_hard and lang_penalty > 0:
            willingness = max(0, willingness - lang_penalty)
        if not related:
            willingness = min(willingness, 35)

        # --- Axis 2: Win-Probability / Resume Fit (0-100, on boilerplate-stripped JD) ---
        evidence: list[str] = []
        unknown: list[str] = []

        # 2a. Domain / track match (up to 30 pts)
        domain_score = 0
        primary_domain_hit = False
        for idx_g, dg in enumerate(domain_groups):
            terms = dg.get("terms") or []
            min_hits = int(dg.get("min_hits", 1))
            pts = int(dg.get("points", 30 if idx_g == 0 else 24))
            label = dg.get("label") or f"领域匹配#{idx_g + 1}"
            m = hits(unique_text, terms)
            if len(m) >= min_hits:
                if pts > domain_score:
                    domain_score = pts
                if idx_g == 0:
                    primary_domain_hit = True
                evidence.append(f"{label}：{'、'.join(m[:5])}")
        if domain_score == 0 and related:
            domain_score = 12 if domain_groups else 20
            if domain_groups:
                unknown.append("未在去噪JD中命中主攻细分领域关键词")

        # 2b. Transferable capabilities (up to 40 pts)
        cap_score = 0
        for cg in cap_groups:
            terms = cg.get("terms") or []
            pts = int(cg.get("points", 10))
            label = cg.get("label") or "核心能力"
            m = hits(unique_text, terms)
            if m:
                cap_score += pts
                evidence.append(f"{label}：{'、'.join(m[:4])}")
        cap_score = min(cap_score, 40)

        # 2c. Dynamic years-of-experience fit (up to 15 pts)
        years = [int(x) for x in _YEARS_RE.findall(req_raw or full_text)]
        if years:
            req_y = max(years)
            if req_y > cand_years + 2:
                exp_score = 7
                unknown.append(f"要求{req_y}年以上（高于当前标称{cand_years}年），需核对硬性年限")
            elif cand_years >= 6 and req_y <= 2:
                exp_score = 10
                unknown.append(f"仅要求{req_y}年左右，存在职级偏低/超配风险")
            else:
                exp_score = 15
                evidence.append(f"年限匹配（JD要求约{req_y}年）")
        else:
            exp_score = 10
            unknown.append("年限要求未披露")

        # 2d. Hard gap / specialist requirement checks (up to 15 pts)
        qual_score = 15
        cap_without_domain: int | None = None
        for gt in gap_triggers:
            terms = gt.get("terms") or []
            label = gt.get("label") or "待核实硬性门槛"
            pen = int(gt.get("penalty", 8))
            m = hits(unique_req or unique_text, terms)
            if m:
                qual_score = max(0, qual_score - pen)
                unknown.append(f"{label}：{'、'.join(m[:5])}")
                if not primary_domain_hit and gt.get("cap_without_domain") is not None:
                    c_val = int(gt["cap_without_domain"])
                    cap_without_domain = c_val if cap_without_domain is None else min(cap_without_domain, c_val)

        if lang_hard:
            unknown.append(f"工作语言要求较高：{lang_text}")

        fit = min(100, domain_score + cap_score + exp_score + qual_score)
        if cap_without_domain is not None:
            fit = min(fit, cap_without_domain)
        if not related or adj_hits:
            fit = min(fit, 45)
        if len(full_text) < short_jd_min:
            fit = min(fit, 42)
            unknown.append("详情正文较短/缺失，需补抓详情页核实")

        # Rule-only caps so unreviewed heuristic scores never leapfrog verified semantic judgments
        rule_w = min(willingness, 84)
        rule_f = min(fit, 88)

        jkey = j["job_key"]
        jdg = judgments.get(jkey)
        reviewed = jdg is not None
        final_w = int(jdg["willingness"]) if reviewed else rule_w
        final_f = int(jdg["resume_fit"]) if reviewed else rule_f
        quadrant = classify_quadrant(final_w, final_f, profile)

        scored.append(
            {
                **j,
                "related": related,
                "hard_excluded": hard_ex,
                "boilerplate_dropped": drop_d + drop_r,
                "unique_desc": unique_desc,
                "unique_req": unique_req,
                "language": (jdg.get("language_verdict") if reviewed and jdg.get("language_verdict") else lang_text),
                "language_hard": lang_hard,
                "lead_signal": (
                    jdg.get("leadership_signal")
                    if reviewed and jdg.get("leadership_signal")
                    else ("正文提及带队/团队建设" if lead_in_jd else "")
                ),
                "level_note": level_note,
                "rule_willingness": rule_w,
                "rule_fit": rule_f,
                "willingness": final_w,
                "resume_fit": final_f,
                "quadrant": quadrant,
                "quadrant_label": QUADRANT_LABELS[quadrant],
                "reviewed": reviewed,
                "verdict": jdg.get("verdict", "") if reviewed else ("规则初筛" if related else "非核心方向"),
                "tier_label": jdg.get("tier", "") if reviewed else "",
                "summary": jdg.get("summary", "") if reviewed else "",
                "strengths": jdg.get("strengths", []) if reviewed else evidence,
                "gaps": jdg.get("gaps", []) if reviewed else unknown,
                "questions": jdg.get("questions", []) if reviewed else [],
                "judged_by": jdg.get("judged_by", "") if reviewed else "rule_v2",
                "judged_at": jdg.get("judged_at", "") if reviewed else "",
                "model_version": MODEL_VERSION,
            }
        )

    scored.sort(
        key=lambda x: (
            int(bool(x["dismissed"])),
            -int(bool(x["related"])),
            -x["willingness"],
            -x["resume_fit"],
            -int(bool(x["reviewed"])),
            x["company"],
            x["source_job_id"],
        )
    )

    # --- Company-level Hiring Signals ---
    signal_buckets = profile.get("signal_buckets") or []
    hiring_signals: dict[str, dict[str, Any]] = {}
    for comp in by_company:
        rel_jobs = [x for x in scored if x["company"] == comp and x["related"] and not x["dismissed"]]
        if not rel_jobs:
            continue
        senior_leads = [x for x in rel_jobs if hits(x["title"], senior_terms) or x["lead_signal"]]
        brand_new = [x for x in rel_jobs if x.get("sighting_count", 1) == 1]

        bucket_counts: dict[str, int] = {}
        tags: list[str] = []
        if len(rel_jobs) >= 10:
            tags.append(f"规模扩编({len(rel_jobs)}岗)")
        elif len(rel_jobs) >= 3:
            tags.append(f"成组放岗({len(rel_jobs)}岗)")

        for sb in signal_buckets:
            b_label = sb.get("label") or "专题聚类"
            b_terms = sb.get("terms") or []
            b_min = int(sb.get("min_count", 2))
            cnt = sum(1 for x in rel_jobs if hits(f"{x['title']} {x['unique_desc']}", b_terms))
            bucket_counts[b_label] = cnt
            if cnt >= b_min:
                tags.append(f"{b_label}({cnt}岗)")

        if senior_leads and len(rel_jobs) <= 5:
            tags.append("稀缺高阶/关键负责人信号")

        hiring_signals[comp] = {
            "related_count": len(rel_jobs),
            "senior_lead_count": len(senior_leads),
            "new_this_run": len(brand_new),
            "bucket_counts": bucket_counts,
            "tags": tags,
            "sample_leads": [x["title"] for x in senior_leads[:3]],
        }

    return scored, hiring_signals
