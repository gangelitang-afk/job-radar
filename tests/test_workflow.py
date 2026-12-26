import json
import shlex
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

import job_radar_cli as cli
from radar_core.boilerplate import shared_sentence_counts, strip_boilerplate
from radar_core.config import DEFAULT_PROFILE
from radar_core.health import SourceOutcome
from radar_core.scoring import classify_quadrant, score_all_jobs
from radar_core.store import RadarStore


def test_boilerplate():
    shared = "我们重视开放与协作。"
    body = shared + "负责供应计划。"
    counts = shared_sentence_counts([("A", "", body)] * 4 + [("B", "", shared), ("C", "", shared)])
    assert strip_boilerplate(body, counts, 3) == (body.replace("。负", "。\n负"), 0)
    assert strip_boilerplate(body, counts, 4) == ("负责供应计划。", 1)
    assert strip_boilerplate(shared, counts, 4) == (shared, 0)


def test_store_delta_and_search(tmp_path):
    with closing(RadarStore(tmp_path / "mock.db")) as db:
        def run(jobs, full=True):
            return db.upsert_company_jobs(db.create_run(), "2026-01-01", "Demo", jobs, complete_coverage=full)
        item = dict(id="1", title="Analyst", description="Reporting and logistics")
        assert run([item, item])["added"] == ["Demo::1"]
        assert run([dict(item, description="SQL")])["changed"] == ["Demo::1"]
        assert not run([dict(item, description="")])["changed"]
        assert db.search_fts("SQL")[0]["sighting_count"] == 3
        assert not run([], False)["missing"]
        assert run([])["missing"] == ["Demo::1"]
        assert not db.search_fts("SQL")
        assert not run([item])["added"]
        db.dismiss_job("Demo::1")
        run([item])
        assert not db.search_fts("Analyst")


@pytest.mark.parametrize("w,f,q", [(75, 75, "Q1"), (75, 74, "Q2"), (74, 75, "Q3"), (74, 74, "Q4")])
def test_quadrants(w, f, q):
    assert classify_quadrant(w, f, DEFAULT_PROFILE).startswith(q)


def test_scoring():
    job = dict(company="Demo", title="Staff Analyst", job_key="Demo::1", source_job_id="1", dismissed=0)
    scored, _ = score_all_jobs([job], {}, DEFAULT_PROFILE, {"Demo": {"tier": 1}})
    assert scored[0]["rule_willingness"] == 84 and scored[0]["resume_fit"] <= 42
    scored, _ = score_all_jobs([job], {"Demo::1": {"willingness": 80, "resume_fit": 91}}, DEFAULT_PROFILE, {})
    assert scored[0]["reviewed"] and scored[0]["quadrant"] == "Q1_priority"
    scored, _ = score_all_jobs([dict(job, title="Intern")], {}, DEFAULT_PROFILE, {})
    assert scored[0]["hard_excluded"] and not scored[0]["related"]


def test_cli_smoke(tmp_path):
    for args in [["init", "--presets", "美团"], ["probe-ats", "--offline", "--url",
                 "https://example.invalid", "--company", "Mock", "--add"], ["doctor"]]:
        out = subprocess.run([sys.executable, "-X", "utf8", str(Path(cli.__file__)),
                              "--data-dir", str(tmp_path / "离线 CLI"), *args], cwd=tmp_path,
                             capture_output=True, encoding="utf8", check=True).stdout
    assert "never-fetched" in out and "skipped-unconfigured" in out


def test_pipeline(tmp_path, monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["radar", "--data-dir", str(tmp_path), *args])
        cli.main()
        return capsys.readouterr().out

    run("init", "--presets", "美团")
    (tmp_path / "profile.json").write_text("{}", "utf-8-sig")
    jobs = [{"id": "42", "title": "Analyst", "description": "SQL"}]
    state = SourceOutcome("美团", "ok", adapter="meituan")
    monkeypatch.setattr(cli, "fetch_company", lambda *a, **kw: (state, jobs))
    run("fetch")
    run("nominate", "--unreviewed")
    key = json.loads((tmp_path / "nominations.json").read_text("utf-8"))["candidates"][0]["job_key"]
    assert key == "美团::42"
    (tmp_path / "judgments.json").write_text(json.dumps([{"job_key": key, "willingness": 91, "resume_fit": 85}]), "utf-8")
    run("apply-judgments")
    run("report")
    assert key in json.loads((tmp_path / "pipeline_tracker.json").read_text("utf-8"))
    assert "Analyst" in (tmp_path / "job_radar_dashboard.html").read_text("utf-8")
    jobs.clear()
    state.state = "rate-limited"
    run("fetch")
    assert "rate-limited" in run("doctor") and key in run("search", "SQL")
    run("report")
    md = next(tmp_path.glob("job_radar_report_*.md")).read_text("utf-8")
    assert "**新增方向相关**：0 条" in md and "**疑似下架/待复核**：0 条" in md
    assert "dismissed" in run("dismiss", key)


def test_readme_matrix(monkeypatch):
    root = Path(cli.__file__).resolve().parents[1]
    docs = [root / f"README{suffix}.md" for suffix in ("", ".ja", ".ko", ".pt-BR", ".es")]
    nav = docs[0].read_text("utf-8").splitlines()[0]
    assert all(f"(./{doc.name})" in nav for doc in docs)
    parsed = []
    for cmd in ("init", "probe_ats", "fetch", "doctor", "nominate", "report", "apply_judgments", "search", "dismiss"):
        monkeypatch.setattr(cli, "cmd_" + cmd, lambda args: parsed.append(args.cmd))
    for doc in docs:
        lines = doc.read_text("utf-8").replace("\\\n", " ").splitlines()
        assert lines[0] == nav
        parsed.clear()
        for line in lines:
            if line.startswith("python scripts/job_radar_cli.py "):
                monkeypatch.setattr(sys, "argv", shlex.split(line)[1:])
                cli.main()
        assert set(parsed) == {"init", "probe-ats", "fetch", "doctor", "nominate",
                               "apply-judgments", "report", "search", "dismiss"}


def test_refresh_does_not_replace_posted_date(tmp_path):
    with closing(RadarStore(tmp_path / "mock.db")) as db:
        for date, actual in [("2026-01-01", True), ("2026-02-02", False)]:
            db.upsert_company_jobs(db.create_run(), date, "Demo", [
                dict(id="1", title="Analyst", published=date, posted_date_true=actual)
            ], complete_coverage=True)
        assert db.load_all_jobs()[0]["published_at"] == "2026-01-01"
