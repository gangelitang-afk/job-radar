"""Render nominations bundle, Four-Quadrant Markdown report, and self-contained HTML dashboard."""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .health import FAILURE_PRIORITY, REMEDIATIONS, STATE_LABELS


def write_nominations(
    scored: list[dict[str, Any]],
    profile: dict[str, Any],
    *,
    limit: int = 35,
    only_unreviewed: bool = False,
    path: Path,
) -> list[dict[str, Any]]:
    """Export top boilerplate-stripped candidates with candidate profile context for AI Judge review."""
    pool = [
        x for x in scored
        if x["related"] and not x["dismissed"] and (not only_unreviewed or not x["reviewed"])
    ]
    pool.sort(
        key=lambda x: (
            int(x["reviewed"]),
            -max(x["rule_willingness"], x["willingness"]),
            -max(x["rule_fit"], x["resume_fit"]),
            x["company"],
        )
    )
    selected = pool[:limit]
    cand_meta = profile.get("candidate") or {}
    bundle = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "candidate_context": {
            "target_role_family": cand_meta.get("target_role_family", ""),
            "years_experience": cand_meta.get("years_experience", 0),
            "summary": cand_meta.get("summary", ""),
            "boundaries": cand_meta.get("boundaries", []),
        },
        "count": len(selected),
        "candidates": [
            {
                "job_key": x["job_key"],
                "company": x["company"],
                "title": x["title"],
                "department": x.get("department", ""),
                "locations": x.get("locations", []),
                "url": x.get("url", ""),
                "first_seen": x.get("first_seen", ""),
                "sighting_count": x.get("sighting_count", 1),
                "published_at": x.get("published_at", ""),
                "posted_date_true": bool(x.get("posted_date_true")),
                "already_reviewed": x["reviewed"],
                "rule_willingness": x["rule_willingness"],
                "rule_fit": x["rule_fit"],
                "rule_quadrant": x["quadrant"],
                "language": x["language"],
                "boilerplate_dropped": x["boilerplate_dropped"],
                "rule_strengths": x.get("strengths", []),
                "rule_gaps": x.get("gaps", []),
                "unique_desc": (x["unique_desc"] or "")[:1600],
                "unique_req": (x["unique_req"] or "")[:1200],
            }
            for x in selected
        ],
    }
    path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return bundle["candidates"]


def render_markdown_report(
    scored: list[dict[str, Any]],
    source_runs: dict[str, dict[str, Any]],
    last_success: dict[str, str],
    hiring_signals: dict[str, dict[str, Any]],
    delta_summary: dict[str, list[dict[str, Any]]],
    profile: dict[str, Any],
    companies: dict[str, dict[str, Any]],
    run_at: str,
    data_dir: Path,
) -> Path:
    date_tag = run_at[:10]
    role_family = (profile.get("candidate") or {}).get("target_role_family") or "岗位机会"
    out_path = data_dir / f"job_radar_report_{date_tag}.md"

    active = [x for x in scored if not x["dismissed"]]
    related = [x for x in active if x["related"]]
    reviewed = [x for x in active if x["reviewed"]]

    q1 = [x for x in reviewed if x["quadrant"] == "Q1_priority"]
    q2 = [x for x in reviewed if x["quadrant"] == "Q2_stretch"]
    q3 = [x for x in reviewed if x["quadrant"] == "Q3_backup"]
    q4 = [x for x in reviewed if x["quadrant"] == "Q4_low"]

    ok_companies = [c for c, sr in source_runs.items() if sr["state"] in ("ok", "no-results", "partial")]
    with_jobs = [c for c, sr in source_runs.items() if (sr.get("raw_count") or 0) > 0]

    lines: list[str] = [
        f"# {role_family} · 机会研判报告（{date_tag}）",
        "",
        f"> 运行时间：`{run_at}` ｜ 引擎：`job-radar`（双维意愿×胜率建模 + SQLite 增量追踪 + JD 样板句去噪 + 语义复核）",
        f"> 覆盖：**{len(companies)}** 家目标公司，**{len(ok_companies)}** 家接口可达，**{len(with_jobs)}** 家返回在招；活跃记录 **{len(active)}** 条，方向初筛 **{len(related)}** 条，深度语义复核 **{len(reviewed)}** 条。",
        "",
    ]

    # 1. Delta
    added = delta_summary.get("added") or []
    changed = delta_summary.get("changed") or []
    missing = delta_summary.get("missing") or []
    lines += ["## 一、本轮增量变化", ""]
    lines.append(f"- **新增方向相关**：{len(added)} 条 ｜ **内容变更**：{len(changed)} 条 ｜ **疑似下架/待复核**：{len(missing)} 条")
    if added:
        lines += ["", "|公司 / 新增岗位|地点|意愿|胜率|象限|首次发现|", "|---|---|---:|---:|---|---|"]
        for x in added[:25]:
            loc = "、".join(x.get("locations") or []) or "待核实"
            title = x["title"].replace("|", "/")
            lines.append(
                f"|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{x['quadrant']}|{x['first_seen'][:10]}|"
            )
    if missing:
        lines += ["", "**疑似下架/本次未返回（需官网二次核验）**："]
        for x in missing[:15]:
            lines.append(f"- {x['company']} · {x['title']}（上次见到：{x['last_seen'][:10]}）")

    # 2. Four Quadrants (Reviewed)
    lines += ["", "## 二、Q1 主攻清单（高意愿 × 高胜率 · 经完整 JD 语义复核）", ""]
    if q1:
        lines += ["|公司 / 岗位|地点|意愿|胜率|语言线索|核心判断与切入点|待核实/反问|", "|---|---|---:|---:|---|---|---|"]
        for x in q1:
            loc = "、".join(x.get("locations") or []) or "待核实"
            title = x["title"].replace("|", "/")
            qs = "；".join(x.get("questions") or x.get("gaps") or [])[:120]
            lines.append(
                f"|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{x['language'].replace('|','/')}|{x['summary'].replace('|','/')}|{qs.replace('|','/')}|"
            )
    else:
        lines.append("尚无经语义复核进入 Q1 的岗位（请先运行 `nominate` 并由 AI 输出 `judgments.json`）。")

    if q2:
        lines += ["", "## 三、Q2 冲刺观察（高意愿 × 存在明确缺口）", ""]
        lines += ["|公司 / 岗位|地点|意愿|胜率|主要缺口与判断|", "|---|---|---:|---:|---|"]
        for x in q2:
            loc = "、".join(x.get("locations") or []) or "待核实"
            title = x["title"].replace("|", "/")
            gap_txt = "；".join(x.get("gaps") or [])
            note = x["summary"] + (f" 缺口：{gap_txt}" if gap_txt and gap_txt not in x["summary"] else "")
            lines.append(f"|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{note.replace('|','/')}|")

    if q3:
        lines += ["", "## 四、Q3 保底试水（高胜率 × 意愿或层级偏保守）", ""]
        lines += ["|公司 / 岗位|地点|意愿|胜率|说明|", "|---|---|---:|---:|---|"]
        for x in q3:
            loc = "、".join(x.get("locations") or []) or "待核实"
            title = x["title"].replace("|", "/")
            lines.append(f"|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{x['summary'].replace('|','/')}|")

    if q4:
        lines += ["", "## 五、Q4 已复核排除 / 明显落差", ""]
        lines += ["|公司 / 岗位|地点|意愿|胜率|排除/落差原因|", "|---|---|---:|---:|---|"]
        for x in q4:
            loc = "、".join(x.get("locations") or []) or "待核实"
            title = x["title"].replace("|", "/")
            lines.append(f"|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{x['summary'].replace('|','/')}|")

    # 3. Company Hiring Signals
    lines += ["", "## 六、公司级招聘信号（聚类与扩编观察）", ""]
    lines += ["|公司|方向岗数|高阶/带队线索|本轮首次出现|信号标签|", "|---|---:|---:|---:|---|"]
    for comp, sig in sorted(hiring_signals.items(), key=lambda kv: (-kv[1]["related_count"], kv[0])):
        tags = " / ".join(sig["tags"]) or "常规在招"
        lines.append(
            f"|{comp}|{sig['related_count']}|{sig['senior_lead_count']}|{sig['new_this_run']}|{tags}|"
        )

    # 4. Doctor View
    lines += ["", "## 七、目标公司来源健康诊断（Doctor 视图）", ""]
    lines += ["|Tier|公司|健康状态|原记录|方向岗|新增|最近成功|范围与修复建议|", "|---|---|---|---:|---:|---:|---|---|"]
    rel_by_comp: dict[str, int] = {}
    for x in related:
        rel_by_comp[x["company"]] = rel_by_comp.get(x["company"], 0) + 1
    def _default_state(company: str) -> str:
        return "skipped-unconfigured" if (companies[company].get("adapter") or "probe") == "probe" else "never-fetched"

    ordered_companies = sorted(
        companies.keys(),
        key=lambda c: (
            companies[c]["tier"],
            FAILURE_PRIORITY.get((source_runs.get(c) or {}).get("state", _default_state(c)), 9),
            c,
        ),
    )
    for comp in ordered_companies:
        sr = source_runs.get(comp) or {"state": _default_state(comp), "raw_count": 0, "new_count": 0, "scope": "", "error": ""}
        st = sr["state"]
        label = STATE_LABELS.get(st, st)
        last_ok = (last_success.get(comp) or "—")[:10]
        detail = sr.get("scope") or ""
        if sr.get("error"):
            detail = f"{detail}｜错误：`{sr['error'][:90]}`"
        if st not in ("ok", "no-results"):
            detail = f"{detail}｜建议：{REMEDIATIONS.get(st, '')}"
        lines.append(
            f"|T{companies[comp]['tier']}|{comp}|{label} (`{st}`)|{sr.get('raw_count',0)}|{rel_by_comp.get(comp,0)}|{sr.get('new_count',0)}|{last_ok}|{detail.replace('|','/')}|"
        )

    # 5. Full Screened List
    lines += ["", "## 八、全部方向相关候选（按意愿度、胜率排序）", ""]
    lines += ["|排序|公司 / 岗位|地点|意愿|胜率|复核|频次|简评|", "|---:|---|---|---:|---:|---|---:|---|"]
    for idx, x in enumerate(related, 1):
        loc = "、".join(x.get("locations") or []) or "待核实"
        title = x["title"].replace("|", "/")
        tag = "已复核" if x["reviewed"] else "初筛"
        note = (x["summary"] if x["reviewed"] else x["level_note"]).replace("|", "/")
        lines.append(
            f"|{idx}|{x['company']} · [{title}]({x.get('url','')})|{loc}|{x['willingness']}|{x['resume_fit']}|{tag}|{x.get('sighting_count',1)}次|{note[:80]}|"
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


_HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>__TITLE__</title>
<style>
  :root {
    --bg: #f8f7f4; --card: #ffffff; --ink: #1f2328; --muted: #59636e;
    --line: #e5e2dc; --accent: #1f5c4e; --q1: #1f6f5b; --q2: #b45309; --q3: #2563eb; --q4: #6b7280;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }
  .wrap { max-width: 1200px; margin: 0 auto; padding: 28px 20px 64px; }
  header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 1px solid var(--line); padding-bottom: 16px; margin-bottom: 20px; }
  h1 { margin: 0; font-size: 22px; font-weight: 700; }
  .meta { color: var(--muted); font-size: 13px; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 20px; }
  .kpi { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .kpi .num { font-size: 24px; font-weight: 700; }
  .kpi .lbl { font-size: 12px; color: var(--muted); }
  .grid-top { display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; margin-bottom: 20px; }
  @media (max-width: 860px) { .grid-top { grid-template-columns: 1fr; } }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 16px; }
  .panel h2 { margin: 0 0 10px; font-size: 15px; }
  .controls { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; align-items: center; }
  input, select { padding: 7px 10px; border: 1px solid var(--line); border-radius: 7px; font-size: 13px; background: #fff; color: var(--ink); }
  input[type="search"] { min-width: 240px; flex: 1; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-weight: 600; color: var(--muted); background: #fbfaf8; position: sticky; top: 0; }
  tr.row-click { cursor: pointer; }
  tr.row-click:hover { background: #f4f7f6; }
  .badge { display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; color: #fff; }
  .Q1_priority { background: var(--q1); } .Q2_stretch { background: var(--q2); }
  .Q3_backup { background: var(--q3); } .Q4_low { background: var(--q4); }
  .rev { background: #e6f4ef; color: #165b4a; padding: 2px 6px; border-radius: 5px; font-size: 11px; }
  .detail { display: none; background: #fcfbf9; }
  .detail.open { display: table-row; }
  .detail-box { padding: 12px; font-size: 12.5px; color: #333; white-space: pre-wrap; }
  .health-list { max-height: 280px; overflow: auto; font-size: 12.5px; }
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1 id="title"></h1>
      <div class="meta" id="meta"></div>
    </div>
  </header>
  <section class="kpis" id="kpis"></section>
  <section class="grid-top">
    <div class="panel">
      <h2>意愿度 × 胜率 四象限分布（方向相关岗）</h2>
      <svg id="scatter" viewBox="0 0 460 280" style="width:100%;height:auto;"></svg>
    </div>
    <div class="panel">
      <h2>来源健康体检（Doctor）</h2>
      <div class="health-list" id="health"></div>
    </div>
  </section>
  <section class="panel">
    <h2>岗位候选清单（点击行展开完整 JD 与缺口分析）</h2>
    <div class="controls">
      <input id="q" type="search" placeholder="搜索公司、岗位、城市、评语..." />
      <select id="fComp"><option value="">全部公司</option></select>
      <select id="fQuad">
        <option value="">全部象限</option>
        <option value="Q1_priority">Q1 主攻</option>
        <option value="Q2_stretch">Q2 冲刺</option>
        <option value="Q3_backup">Q3 保底</option>
        <option value="Q4_low">Q4 观察/淘汰</option>
      </select>
      <label style="font-size:13px;"><input type="checkbox" id="fRev" /> 仅看已语义复核</label>
    </div>
    <div style="overflow:auto;">
      <table>
        <thead><tr><th>公司 / 岗位</th><th>城市</th><th>意愿</th><th>胜率</th><th>象限</th><th>状态</th><th>核心判断</th></tr></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </section>
</div>
<script>
const DATA = __PAYLOAD__;
document.getElementById('title').textContent = DATA.title;
document.getElementById('meta').textContent = `更新于 ${DATA.stamp} ｜ 阈值：意愿≥${DATA.wHi} / 胜率≥${DATA.fHi}`;

const rel = DATA.records.filter(r => r.related);
const rev = rel.filter(r => r.reviewed);
const q1 = rev.filter(r => r.quadrant === 'Q1_priority');
const kpiItems = [
  ['目标公司', DATA.coverage.length],
  ['方向相关岗', rel.length],
  ['已语义复核', rev.length],
  ['Q1 主攻岗', q1.length],
];
document.getElementById('kpis').innerHTML = kpiItems.map(([l, n]) =>
  `<div class="kpi"><div class="num">${n}</div><div class="lbl">${l}</div></div>`
).join('');

// Populate company filter
const comps = [...new Set(rel.map(r => r.company))].sort();
const fComp = document.getElementById('fComp');
comps.forEach(c => { const o = document.createElement('option'); o.value = c; o.textContent = c; fComp.appendChild(o); });

// Render health list
document.getElementById('health').innerHTML = `<table><thead><tr><th>公司</th><th>状态</th><th>原/相关</th></tr></thead><tbody>` +
  DATA.coverage.map(c => `<tr><td>${esc(c.company)}</td><td>${esc(c.status)}</td><td>${c.total}/${c.related}</td></tr>`).join('') +
  `</tbody></table>`;

// Render inline SVG scatter plot
(function renderScatter() {
  const svg = document.getElementById('scatter');
  const padL = 42, padR = 16, padT = 14, padB = 34, W = 460, H = 280;
  const x = v => padL + (v / 100) * (W - padL - padR);
  const y = v => H - padB - (v / 100) * (H - padT - padB);
  const colors = { Q1_priority: '#1f6f5b', Q2_stretch: '#b45309', Q3_backup: '#2563eb', Q4_low: '#9ca3af' };
  let parts = [];
  parts.push(`<rect x="${padL}" y="${padT}" width="${W-padL-padR}" height="${H-padT-padB}" fill="#fbfaf8" stroke="#e5e2dc"/>`);
  parts.push(`<line x1="${x(DATA.fHi)}" y1="${padT}" x2="${x(DATA.fHi)}" y2="${H-padB}" stroke="#cbd5e1" stroke-dasharray="4 3"/>`);
  parts.push(`<line x1="${padL}" y1="${y(DATA.wHi)}" x2="${W-padR}" y2="${y(DATA.wHi)}" stroke="#cbd5e1" stroke-dasharray="4 3"/>`);
  parts.push(`<text x="${W-padR-4}" y="${padT+14}" text-anchor="end" font-size="10" fill="#1f6f5b">Q1 主攻</text>`);
  parts.push(`<text x="${padL+6}" y="${padT+14}" font-size="10" fill="#b45309">Q2 冲刺</text>`);
  parts.push(`<text x="${W/2}" y="${H-8}" text-anchor="middle" font-size="11" fill="#59636e">胜率 / 履历匹配度 (0-100)</text>`);
  parts.push(`<text x="12" y="${H/2}" text-anchor="middle" font-size="11" fill="#59636e" transform="rotate(-90 12 ${H/2})">意愿度 (0-100)</text>`);
  rel.forEach(r => {
    const cx = x(r.b || 0), cy = y(r.a || 0);
    const fill = colors[r.quadrant] || '#9ca3af';
    const rad = r.reviewed ? 5 : 3.2;
    const op = r.reviewed ? 0.9 : 0.45;
    parts.push(`<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${rad}" fill="${fill}" fill-opacity="${op}"><title>${esc(r.company)} · ${esc(r.title)} (意愿${r.a}/胜率${r.b})</title></circle>`);
  });
  svg.innerHTML = parts.join('');
})();

function esc(s) { return String(s||'').replace(/[&<>"]/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m])); }
function renderTable() {
  const q = document.getElementById('q').value.trim().toLowerCase();
  const c = fComp.value, qd = document.getElementById('fQuad').value, onlyRev = document.getElementById('fRev').checked;
  const rows = rel.filter(r => {
    if (c && r.company !== c) return false;
    if (qd && r.quadrant !== qd) return false;
    if (onlyRev && !r.reviewed) return false;
    if (q && !`${r.company} ${r.title} ${r.city} ${r.note}`.toLowerCase().includes(q)) return false;
    return true;
  });
  const tbody = document.getElementById('tbody');
  tbody.innerHTML = rows.map((r, i) => `
    <tr class="row-click" onclick="document.getElementById('d_${i}').classList.toggle('open')">
      <td><strong>${esc(r.company)}</strong> · <a href="${esc(/^https?:[/][/]/i.test(r.url) ? r.url : '#')}" target="_blank" onclick="event.stopPropagation()">${esc(r.title)}</a></td>
      <td>${esc(r.city || '待核实')}</td>
      <td>${r.a}</td>
      <td>${r.b}</td>
      <td><span class="badge ${esc(r.quadrant)}">${esc(r.quadrant.split('_')[0])}</span></td>
      <td>${r.reviewed ? '<span class="rev">已复核</span>' : '初筛'}</td>
      <td>${esc((r.note || '').slice(0, 90))}</td>
    </tr>
    <tr id="d_${i}" class="detail"><td colspan="7"><div class="detail-box"><strong>优势：</strong>${esc((r.strengths||[]).join('；')||'—')}\n<strong>缺口/待核：</strong>${esc((r.gaps||[]).join('；')||'—')}\n<strong>反问建议：</strong>${esc((r.questions||[]).join('；')||'—')}\n\n<strong>岗位职责：</strong>\n${esc((r.desc||'').slice(0, 1200))}\n\n<strong>任职要求：</strong>\n${esc((r.req||'').slice(0, 1000))}</div></td></tr>
  `).join('');
}
['q','fComp','fQuad','fRev'].forEach(id => document.getElementById(id).addEventListener('input', renderTable));
renderTable();
</script>
</body>
</html>
"""


def render_html_dashboard(
    scored: list[dict[str, Any]],
    source_runs: dict[str, dict[str, Any]],
    profile: dict[str, Any],
    companies: dict[str, dict[str, Any]],
    run_at: str,
    data_dir: Path,
) -> Path:
    """Render a self-contained zero-CDN interactive HTML dashboard."""
    role_family = (profile.get("candidate") or {}).get("target_role_family") or "Job Radar"
    qt = profile.get("quadrant_thresholds") or {}
    records = []
    for x in scored:
        if x["dismissed"]:
            continue
        records.append(
            {
                "company": x["company"],
                "title": x["title"],
                "url": x.get("url") or "",
                "city": " / ".join(x.get("locations") or []),
                "a": x["willingness"],
                "b": x["resume_fit"],
                "quadrant": x["quadrant"],
                "note": x["summary"] if x["reviewed"] else (x["level_note"] if x["related"] else ""),
                "related": bool(x["related"]),
                "reviewed": bool(x["reviewed"]),
                "strengths": x.get("strengths") or [],
                "gaps": x.get("gaps") or [],
                "questions": x.get("questions") or [],
                "desc": x.get("unique_desc") or x.get("description") or "",
                "req": x.get("unique_req") or x.get("requirement") or "",
            }
        )

    rel_counts: dict[str, int] = {}
    tot_counts: dict[str, int] = {}
    for r in records:
        tot_counts[r["company"]] = tot_counts.get(r["company"], 0) + 1
        if r["related"]:
            rel_counts[r["company"]] = rel_counts.get(r["company"], 0) + 1

    coverage = []
    for comp in companies:
        def_st = "skipped-unconfigured" if (companies[comp].get("adapter") or "probe") == "probe" else "never-fetched"
        sr = source_runs.get(comp) or {"state": def_st, "scope": ""}
        st = sr["state"]
        coverage.append(
            {
                "company": comp,
                "total": tot_counts.get(comp, 0),
                "related": rel_counts.get(comp, 0),
                "status": f"{STATE_LABELS.get(st, st)} ({st})",
                "scope": sr.get("scope") or "",
            }
        )

    payload = {
        "title": f"{role_family} · 机会雷达看板",
        "stamp": run_at[:16].replace("T", " "),
        "wHi": int(qt.get("willingness_high", 75)),
        "fHi": int(qt.get("fit_high", 75)),
        "records": records,
        "coverage": coverage,
    }
    html_out = _HTML_TEMPLATE.replace("__TITLE__", html.escape(payload["title"])).replace(
        "__PAYLOAD__", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    )
    out = data_dir / "job_radar_dashboard.html"
    out.write_text(html_out, encoding="utf-8")
    return out
