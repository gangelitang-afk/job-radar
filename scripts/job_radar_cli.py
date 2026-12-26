"""Unified config-driven CLI for the Job Opportunity Radar skill.

Subcommands:
  init             Initialize a workspace data directory with profile.json & companies.json
  probe-ats        Probe a company's public career URL and suggest an ATS adapter config
  fetch            Fetch public official career sites, compute delta, update SQLite
  doctor           Show typed source health diagnostics and repair guidance
  nominate         Export top boilerplate-stripped candidates to nominations.json for AI Judge
  apply-judgments  Import structured AI/human judgments JSON into SQLite
  report           Render Four-Quadrant Markdown report, interactive HTML dashboard, & tracker
  search           Full-text search across active local JDs (SQLite FTS5)
  dismiss          Permanently mute an irrelevant/closed job_key across future runs
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import shutil
import sys
from pathlib import Path

# Ensure sibling radar_core is importable regardless of current working directory
sys.path.insert(0, str(Path(__file__).resolve().parent))

from radar_core.adapters import fetch_company
from radar_core.config import EXAMPLES_DIR, load_ats_catalog, load_workspace
from radar_core.health import FAILURE_PRIORITY, OK, REMEDIATIONS
from radar_core.probe import probe_company_ats
from radar_core.render import render_html_dashboard, render_markdown_report, write_nominations
from radar_core.scoring import is_direction_relevant, is_hard_excluded, score_all_jobs
from radar_core.store import RadarStore, now_iso


def cmd_init(args: argparse.Namespace) -> None:
    data_dir = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    profile_dst = data_dir / "profile.json"
    companies_dst = data_dir / "companies.json"

    if not profile_dst.exists() or args.force:
        shutil.copyfile(EXAMPLES_DIR / "profile.example.json", profile_dst)
        print(f"Created {profile_dst}")
    else:
        print(f"Kept existing {profile_dst}")

    if not companies_dst.exists() or args.force:
        if args.presets:
            catalog = load_ats_catalog()
            chosen: dict = {}
            missing: list[str] = []
            for name in args.presets:
                if name in catalog:
                    chosen[name] = catalog[name]
                else:
                    missing.append(name)
            companies_dst.write_text(
                json.dumps({"companies": chosen}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"Created {companies_dst} with {len(chosen)} presets.")
            if missing:
                print(f"Warning: presets not in catalog (use probe-ats): {', '.join(missing)}")
        else:
            shutil.copyfile(EXAMPLES_DIR / "companies.example.json", companies_dst)
            print(f"Created {companies_dst}")
    else:
        print(f"Kept existing {companies_dst}")


def cmd_probe_ats(args: argparse.Namespace) -> None:
    res = probe_company_ats(args.url, fetch_html=not args.offline)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.add:
        if not args.company:
            raise SystemExit("--company is required when using --add")
        data_dir = Path(args.data_dir).resolve()
        cpath = data_dir / "companies.json"
        if cpath.exists():
            raw = json.loads(cpath.read_text(encoding="utf-8"))
            container = raw["companies"] if isinstance(raw, dict) and "companies" in raw else raw
        else:
            data_dir.mkdir(parents=True, exist_ok=True)
            container = {}
        entry = dict(res["config"])
        entry["tier"] = args.tier
        container[args.company] = entry
        cpath.write_text(json.dumps({"companies": container}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Added `{args.company}` (adapter={entry['adapter']}, tier={args.tier}) -> {cpath}")


def cmd_fetch(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        names = args.only or list(ws.companies.keys())
        unknown = [n for n in names if n not in ws.companies]
        if unknown:
            raise SystemExit(f"Unknown companies in --only: {', '.join(unknown)}")
        if args.tier:
            names = [n for n in names if int(ws.companies[n].get("tier", 3)) <= args.tier]

        run_at = now_iso()
        run_id = store.create_run(mode="live", note=f"fetch {len(names)} companies", run_at=run_at)
        keywords = ws.search_keywords
        rel_fn = lambda t: is_direction_relevant(t, ws.profile) and not is_hard_excluded(t, ws.profile)

        delta_all = {"added": [], "changed": [], "missing": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            fut_map = {
                pool.submit(fetch_company, n, ws.companies[n], keywords, relevance_fn=rel_fn): n
                for n in names
            }
            for fut in concurrent.futures.as_completed(fut_map):
                outcome, jobs = fut.result()
                rel_cnt = sum(1 for j in jobs if rel_fn(j.get("title", "")))
                outcome.relevant_count = rel_cnt
                if outcome.usable and jobs is not None:
                    delta = store.upsert_company_jobs(
                        run_id,
                        run_at,
                        outcome.company,
                        jobs,
                        complete_coverage=(outcome.state == OK),
                    )
                else:
                    delta = {"added": [], "changed": [], "missing": []}
                store.record_source_run(
                    run_id,
                    outcome.company,
                    outcome.adapter,
                    outcome.state,
                    outcome.scope,
                    len(jobs),
                    rel_cnt,
                    delta,
                    error=outcome.error,
                    source_updated=outcome.source_updated,
                )
                for k in delta_all:
                    delta_all[k].extend(delta[k])
                print(
                    f"{outcome.company:12s} | {outcome.state:20s} | raw={len(jobs):4d} | rel={rel_cnt:3d} | "
                    f"+{len(delta['added'])} ~{len(delta['changed'])} -{len(delta['missing'])}"
                    + (f" | {outcome.error[:60]}" if outcome.error else ""),
                    flush=True,
                )

        delta_path = ws.data_dir / "latest_delta.json"
        delta_path.write_text(
            json.dumps({"run_id": run_id, "run_at": run_at, **delta_all}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            f"DONE run_id={run_id} added={len(delta_all['added'])} changed={len(delta_all['changed'])} missing={len(delta_all['missing'])}",
            flush=True,
        )
    finally:
        store.close()


def cmd_doctor(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        runs = store.latest_source_runs()
        last_ok = store.last_success_by_company()
        def _default_state(company: str) -> str:
            return "skipped-unconfigured" if (ws.companies[company].get("adapter") or "probe") == "probe" else "never-fetched"

        ordered = sorted(
            ws.companies.keys(),
            key=lambda c: (
                FAILURE_PRIORITY.get((runs.get(c) or {}).get("state", _default_state(c)), 9),
                int(ws.companies[c].get("tier", 3)),
                c,
            ),
        )
        print(f"{'公司':12s} {'Tier':4s} {'状态':20s} {'记录':5s} {'方向':4s} {'最近成功':10s} {'建议/错误'}")
        print("-" * 100)
        for c in ordered:
            sr = runs.get(c) or {"state": _default_state(c), "raw_count": 0, "relevant_count": 0, "error": ""}
            st = sr["state"]
            hint = sr.get("error") or REMEDIATIONS.get(st, "")
            print(
                f"{c:12s} T{int(ws.companies[c].get('tier', 3)):<3d} {st:20s} {sr.get('raw_count', 0):5d} "
                f"{sr.get('relevant_count', 0):4d} {(last_ok.get(c) or '—')[:10]:10s} {hint[:55]}"
            )
    finally:
        store.close()


def cmd_nominate(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        jobs = store.load_all_jobs(include_missing=False)
        judgments = store.load_judgments()
        scored, _ = score_all_jobs(jobs, judgments, ws.profile, ws.companies)
        cands = write_nominations(
            scored,
            ws.profile,
            limit=args.limit,
            only_unreviewed=args.unreviewed,
            path=ws.nominations_path,
        )
        print(f"Nominated {len(cands)} candidates -> {ws.nominations_path}")
    finally:
        store.close()


def cmd_apply_judgments(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    path = Path(args.file) if args.file else ws.judgments_path
    items = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(items, dict) and "judgments" in items:
        items = items["judgments"]
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        saved = store.save_judgments(items)
        print(f"Saved {saved} structured judgments into SQLite and synced {ws.judgments_path}")
    finally:
        store.close()


def cmd_report(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        latest = store.latest_run()
        run_at = latest["run_at"] if latest else now_iso()
        jobs = store.load_all_jobs(include_missing=False)
        all_jobs_map = {j["job_key"]: j for j in store.load_all_jobs(include_missing=True)}
        judgments = store.load_judgments()
        scored, signals = score_all_jobs(jobs, judgments, ws.profile, ws.companies)
        scored_map = {x["job_key"]: x for x in scored}

        delta_summary = {"added": [], "changed": [], "missing": []}
        delta_path = ws.data_dir / "latest_delta.json"
        if latest and delta_path.exists():
            raw_delta = json.loads(delta_path.read_text(encoding="utf-8-sig"))
            if raw_delta.get("run_id") == latest["id"]:
                for category in ("added", "changed"):
                    delta_summary[category] = [
                        scored_map[k] for k in raw_delta.get(category, [])
                        if k in scored_map and scored_map[k]["related"] and not scored_map[k]["dismissed"]
                    ]
                delta_summary["added"].sort(key=lambda x: (-x["willingness"], -x["resume_fit"], x["company"]))
                for key in raw_delta.get("missing", []):
                    j = all_jobs_map.get(key)
                    if j and not j["dismissed"] and is_direction_relevant(j["title"], ws.profile) and not is_hard_excluded(j["title"], ws.profile):
                        delta_summary["missing"].append(j)
        for signal in signals.values():
            signal["new_this_run"] = 0
        for job in delta_summary["added"]:
            signals[job["company"]]["new_this_run"] += 1

        source_runs = store.latest_source_runs()
        last_ok = store.last_success_by_company()
        md_path = render_markdown_report(
            scored, source_runs, last_ok, signals, delta_summary, ws.profile, ws.companies, run_at, ws.data_dir
        )
        html_path = render_html_dashboard(scored, source_runs, ws.profile, ws.companies, run_at, ws.data_dir)

        priority = [x for x in scored if x["reviewed"] and x["quadrant"] == "Q1_priority" and not x["dismissed"]]
        tracker = store.ensure_tracker_file(priority)

        print(f"Markdown report : {md_path}")
        print(f"HTML dashboard  : {html_path}")
        print(f"Tracker entries : {len(tracker)}")
        print(
            f"Active jobs     : {len(scored)} | Related: {sum(1 for x in scored if x['related'] and not x['dismissed'])} "
            f"| Reviewed: {sum(1 for x in scored if x['reviewed'])}"
        )
    finally:
        store.close()


def cmd_search(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        rows = store.search_fts(args.query, limit=args.limit)
        for r in rows:
            locs = "/".join(r.get("locations") or []) or "—"
            print(f"{r['job_key']} | {r['title']} | {locs} | {r.get('url','')}")
        print(f"Total hits: {len(rows)}")
    finally:
        store.close()


def cmd_dismiss(args: argparse.Namespace) -> None:
    ws = load_workspace(args.data_dir)
    store = RadarStore(ws.db_path, ws.judgments_path, ws.tracker_path)
    try:
        ok = store.dismiss_job(args.job_key, args.reason)
        print("dismissed" if ok else "not_found", args.job_key)
    finally:
        store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Job Opportunity Radar CLI (config-driven)")
    parser.add_argument("--data-dir", default="./job_radar_data", help="Workspace directory storing profile.json, companies.json, and SQLite DB")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize workspace profile.json & companies.json")
    p_init.add_argument("--presets", nargs="*", help="Company names to copy from built-in ats-catalog.json")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config files")

    p_probe = sub.add_parser("probe-ats", help="Detect ATS adapter from a public career site URL")
    p_probe.add_argument("--url", required=True, help="Official company career page URL")
    p_probe.add_argument("--company", default="", help="Company name (required with --add)")
    p_probe.add_argument("--tier", type=int, default=2, choices=[1, 2, 3])
    p_probe.add_argument("--add", action="store_true", help="Write detected config into companies.json")
    p_probe.add_argument("--offline", action="store_true", help="Detect from URL patterns only without HTTP fetch")

    p_fetch = sub.add_parser("fetch", help="Fetch public official career sites into SQLite")
    p_fetch.add_argument("--only", nargs="+", help="Restrict fetch to specific company names")
    p_fetch.add_argument("--tier", type=int, choices=[1, 2, 3], help="Fetch companies with tier <= N")
    p_fetch.add_argument("--workers", type=int, default=6)

    sub.add_parser("doctor", help="Show typed source health diagnostics")

    p_nom = sub.add_parser("nominate", help="Export boilerplate-stripped top candidates for AI review")
    p_nom.add_argument("--limit", type=int, default=35)
    p_nom.add_argument("--unreviewed", action="store_true")

    p_apply = sub.add_parser("apply-judgments", help="Import structured AI/human judgments JSON")
    p_apply.add_argument("--file", default="")

    sub.add_parser("report", help="Render Four-Quadrant Markdown report & interactive HTML dashboard")

    p_search = sub.add_parser("search", help="Full-text search across local jobs DB")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)

    p_dis = sub.add_parser("dismiss", help="Permanently mute a job_key")
    p_dis.add_argument("job_key")
    p_dis.add_argument("--reason", default="")

    args = parser.parse_args()
    handlers = {
        "init": cmd_init,
        "probe-ats": cmd_probe_ats,
        "fetch": cmd_fetch,
        "doctor": cmd_doctor,
        "nominate": cmd_nominate,
        "apply-judgments": cmd_apply_judgments,
        "report": cmd_report,
        "search": cmd_search,
        "dismiss": cmd_dismiss,
    }
    handlers[args.cmd](args)


if __name__ == "__main__":
    main()
