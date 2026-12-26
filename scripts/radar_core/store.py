"""SQLite WAL + FTS5 persistent store for job opportunity tracking."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'live',
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS source_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    company TEXT NOT NULL,
    adapter TEXT DEFAULT '',
    state TEXT NOT NULL,
    scope TEXT DEFAULT '',
    raw_count INTEGER DEFAULT 0,
    relevant_count INTEGER DEFAULT 0,
    new_count INTEGER DEFAULT 0,
    changed_count INTEGER DEFAULT 0,
    missing_count INTEGER DEFAULT 0,
    error TEXT DEFAULT '',
    source_updated TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_source_runs_company ON source_runs(company, run_id);

CREATE TABLE IF NOT EXISTS jobs (
    job_key TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    source_job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    department TEXT DEFAULT '',
    locations_json TEXT DEFAULT '[]',
    url TEXT DEFAULT '',
    level_raw TEXT DEFAULT '',
    experience_raw TEXT DEFAULT '',
    description TEXT DEFAULT '',
    requirement TEXT DEFAULT '',
    published_at TEXT DEFAULT '',
    posted_date_true INTEGER DEFAULT 0,
    content_hash TEXT DEFAULT '',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    last_run_id INTEGER,
    sighting_count INTEGER DEFAULT 1,
    status TEXT DEFAULT 'active',
    dismissed INTEGER DEFAULT 0,
    dismiss_reason TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_jobs_company_status ON jobs(company, status);

CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
    company, title, department, description, requirement,
    content='jobs',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS jobs_ai AFTER INSERT ON jobs BEGIN
    INSERT INTO jobs_fts(rowid, company, title, department, description, requirement)
    VALUES (new.rowid, new.company, new.title, new.department, new.description, new.requirement);
END;

CREATE TRIGGER IF NOT EXISTS jobs_ad AFTER DELETE ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, company, title, department, description, requirement)
    VALUES ('delete', old.rowid, old.company, old.title, old.department, old.description, old.requirement);
END;

CREATE TRIGGER IF NOT EXISTS jobs_au AFTER UPDATE ON jobs BEGIN
    INSERT INTO jobs_fts(jobs_fts, rowid, company, title, department, description, requirement)
    VALUES ('delete', old.rowid, old.company, old.title, old.department, old.description, old.requirement);
    INSERT INTO jobs_fts(rowid, company, title, department, description, requirement)
    VALUES (new.rowid, new.company, new.title, new.department, new.description, new.requirement);
END;

CREATE TABLE IF NOT EXISTS judgments (
    job_key TEXT PRIMARY KEY REFERENCES jobs(job_key) ON DELETE CASCADE,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    willingness INTEGER,
    resume_fit INTEGER,
    verdict TEXT DEFAULT '',
    tier TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    strengths_json TEXT DEFAULT '[]',
    gaps_json TEXT DEFAULT '[]',
    questions_json TEXT DEFAULT '[]',
    language_verdict TEXT DEFAULT '',
    leadership_signal TEXT DEFAULT '',
    judged_by TEXT DEFAULT 'ai',
    judged_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_actions (
    job_key TEXT PRIMARY KEY REFERENCES jobs(job_key) ON DELETE CASCADE,
    stage TEXT DEFAULT '待核验',
    contact_clue TEXT DEFAULT '',
    verified_notes TEXT DEFAULT '',
    feedback TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def make_job_key(company: str, source_job_id: str) -> str:
    return f"{company}::{source_job_id}"


def content_digest(job: dict[str, Any]) -> str:
    payload = {
        "title": str(job.get("title") or "").strip(),
        "locations": sorted(str(x).strip() for x in (job.get("locations") or []) if x),
        "description": str(job.get("description") or "").strip(),
        "requirement": str(job.get("requirement") or "").strip(),
        "level": str(job.get("level") or "").strip(),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class RadarStore:
    def __init__(self, db_path: Path, judgments_path: Path | None = None, tracker_path: Path | None = None):
        self.db_path = Path(db_path)
        self.judgments_path = Path(judgments_path) if judgments_path else self.db_path.parent / "judgments.json"
        self.tracker_path = Path(tracker_path) if tracker_path else self.db_path.parent / "pipeline_tracker.json"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def create_run(self, mode: str = "live", note: str = "", run_at: str | None = None) -> int:
        ts = run_at or now_iso()
        cur = self.conn.execute("INSERT INTO runs(run_at, mode, note) VALUES (?, ?, ?)", (ts, mode, note))
        self.conn.commit()
        return int(cur.lastrowid)

    def latest_run(self, mode: str | None = None) -> sqlite3.Row | None:
        if mode:
            return self.conn.execute("SELECT * FROM runs WHERE mode=? ORDER BY id DESC LIMIT 1", (mode,)).fetchone()
        return self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()

    def upsert_company_jobs(
        self,
        run_id: int,
        run_at: str,
        company: str,
        jobs: list[dict[str, Any]],
        *,
        complete_coverage: bool,
    ) -> dict[str, list[str]]:
        """Upsert fetched jobs for one company and compute real delta vs existing rows."""
        existing = {
            row["job_key"]: dict(row)
            for row in self.conn.execute("SELECT * FROM jobs WHERE company=?", (company,)).fetchall()
        }
        seen_keys: set[str] = set()
        added: list[str] = []
        changed: list[str] = []
        missing: list[str] = []

        for job in jobs:
            sid = str(job.get("id") or job.get("url") or job.get("title") or "").strip()
            if not sid:
                continue
            jkey = make_job_key(company, sid)
            if jkey in seen_keys:
                continue
            seen_keys.add(jkey)

            locs = [str(x).strip() for x in (job.get("locations") or []) if x and str(x).strip()]
            desc = str(job.get("description") or "").strip()
            req = str(job.get("requirement") or "").strip()
            pub = str(job.get("published") or job.get("updated") or "").strip()
            pub_true = int(bool(pub and job.get("posted_date_true")))
            chash = content_digest(job)

            old = existing.get(jkey)
            if old is None:
                added.append(jkey)
                self.conn.execute(
                    """
                    INSERT INTO jobs(
                        job_key, company, source_job_id, title, department, locations_json,
                        url, level_raw, experience_raw, description, requirement,
                        published_at, posted_date_true, content_hash,
                        first_seen, last_seen, last_run_id, sighting_count, status
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'active')
                    """,
                    (
                        jkey,
                        company,
                        sid,
                        str(job.get("title") or "").strip(),
                        str(job.get("department") or "").strip(),
                        json.dumps(locs, ensure_ascii=False),
                        str(job.get("url") or "").strip(),
                        str(job.get("level") or "").strip(),
                        str(job.get("experience") or "").strip(),
                        desc,
                        req,
                        pub,
                        pub_true,
                        chash,
                        run_at,
                        run_at,
                        run_id,
                    ),
                )
            else:
                # An update timestamp must never masquerade as a publication date.
                if old["posted_date_true"] and not pub_true:
                    pub = old["published_at"]
                # Keep absent fields, but accept genuine shorter edits and hash what we store.
                final_desc = desc or old["description"]
                final_req = req or old["requirement"]
                chash = content_digest({
                    "description": final_desc, "requirement": final_req,
                    "title": job.get("title") or old["title"],
                    "locations": locs or json.loads(old["locations_json"] or "[]"),
                    "level": job.get("level") or old["level_raw"],
                })
                if old["content_hash"] != chash:
                    changed.append(jkey)
                self.conn.execute(
                    """
                    UPDATE jobs SET
                        title=?, department=?, locations_json=?, url=?,
                        level_raw=?, experience_raw=?, description=?, requirement=?,
                        published_at=?, posted_date_true=?, content_hash=?,
                        last_seen=?, last_run_id=?, sighting_count=sighting_count+1,
                        status='active'
                    WHERE job_key=?
                    """,
                    (
                        str(job.get("title") or old["title"]).strip(),
                        str(job.get("department") or old["department"] or "").strip(),
                        json.dumps(locs or json.loads(old["locations_json"] or "[]"), ensure_ascii=False),
                        str(job.get("url") or old["url"] or "").strip(),
                        str(job.get("level") or old["level_raw"] or "").strip(),
                        str(job.get("experience") or old["experience_raw"] or "").strip(),
                        final_desc,
                        final_req,
                        pub or old["published_at"] or "",
                        max(pub_true, int(old["posted_date_true"] or 0)),
                        chash,
                        run_at,
                        run_id,
                        jkey,
                    ),
                )

        if complete_coverage:
            for jkey, old in existing.items():
                if old["status"] == "active" and jkey not in seen_keys:
                    missing.append(jkey)
                    self.conn.execute("UPDATE jobs SET status='missing_needs_confirmation' WHERE job_key=?", (jkey,))

        self.conn.commit()
        return {"added": added, "changed": changed, "missing": missing}

    def record_source_run(
        self,
        run_id: int,
        company: str,
        adapter: str,
        state: str,
        scope: str,
        raw_count: int,
        relevant_count: int,
        delta: dict[str, list[str]],
        error: str = "",
        source_updated: str = "",
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO source_runs(
                run_id, company, adapter, state, scope, raw_count, relevant_count,
                new_count, changed_count, missing_count, error, source_updated
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                run_id,
                company,
                adapter,
                state,
                scope,
                raw_count,
                relevant_count,
                len(delta.get("added") or []),
                len(delta.get("changed") or []),
                len(delta.get("missing") or []),
                error,
                source_updated,
            ),
        )
        self.conn.commit()

    def latest_source_runs(self) -> dict[str, dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT sr.*, r.run_at
            FROM source_runs sr
            JOIN runs r ON r.id = sr.run_id
            WHERE sr.id IN (SELECT MAX(id) FROM source_runs GROUP BY company)
            """
        ).fetchall()
        return {row["company"]: dict(row) for row in rows}

    def last_success_by_company(self) -> dict[str, str]:
        rows = self.conn.execute(
            """
            SELECT sr.company, MAX(r.run_at) AS last_ok
            FROM source_runs sr
            JOIN runs r ON r.id = sr.run_id
            WHERE sr.state IN ('ok', 'no-results', 'partial')
            GROUP BY sr.company
            """
        ).fetchall()
        return {row["company"]: row["last_ok"] for row in rows}

    def load_all_jobs(self, include_missing: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM jobs" if include_missing else "SELECT * FROM jobs WHERE status='active'"
        rows = self.conn.execute(sql).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["locations"] = json.loads(d.get("locations_json") or "[]")
            out.append(d)
        return out

    def search_fts(self, query: str, limit: int = 25) -> list[dict[str, Any]]:
        """Full-text search across active jobs using SQLite FTS5 (fallback to LIKE for CJK substrings)."""
        try:
            rows = self.conn.execute(
                """
                SELECT j.*
                FROM jobs_fts f
                JOIN jobs j ON j.rowid = f.rowid
                WHERE jobs_fts MATCH ? AND j.status='active' AND j.dismissed=0
                LIMIT ?
                """,
                (query, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if not rows:
            like = f"%{query}%"
            rows = self.conn.execute(
                """
                SELECT * FROM jobs
                WHERE status='active' AND dismissed=0
                  AND (company LIKE ? OR title LIKE ? OR description LIKE ? OR requirement LIKE ?)
                LIMIT ?
                """,
                (like, like, like, like, limit),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["locations"] = json.loads(d.get("locations_json") or "[]")
            out.append(d)
        return out

    def load_judgments(self) -> dict[str, dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM judgments").fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            d = dict(r)
            d["strengths"] = json.loads(d.get("strengths_json") or "[]")
            d["gaps"] = json.loads(d.get("gaps_json") or "[]")
            d["questions"] = json.loads(d.get("questions_json") or "[]")
            out[d["job_key"]] = d
        return out

    def save_judgments(self, items: list[dict[str, Any]], judged_by: str = "ai") -> int:
        ts = now_iso()
        saved = 0
        for item in items:
            jkey = str(item.get("job_key") or "").strip()
            if not jkey:
                continue
            row = self.conn.execute("SELECT company, title FROM jobs WHERE job_key=?", (jkey,)).fetchone()
            if row is None:
                continue
            self.conn.execute(
                """
                INSERT INTO judgments(
                    job_key, company, title, willingness, resume_fit, verdict, tier,
                    summary, strengths_json, gaps_json, questions_json,
                    language_verdict, leadership_signal, judged_by, judged_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(job_key) DO UPDATE SET
                    willingness=excluded.willingness,
                    resume_fit=excluded.resume_fit,
                    verdict=excluded.verdict,
                    tier=excluded.tier,
                    summary=excluded.summary,
                    strengths_json=excluded.strengths_json,
                    gaps_json=excluded.gaps_json,
                    questions_json=excluded.questions_json,
                    language_verdict=excluded.language_verdict,
                    leadership_signal=excluded.leadership_signal,
                    judged_by=excluded.judged_by,
                    judged_at=excluded.judged_at
                """,
                (
                    jkey,
                    row["company"],
                    row["title"],
                    int(item["willingness"]),
                    int(item["resume_fit"]),
                    str(item.get("verdict") or ""),
                    str(item.get("tier") or ""),
                    str(item.get("summary") or ""),
                    json.dumps(item.get("strengths") or [], ensure_ascii=False),
                    json.dumps(item.get("gaps") or [], ensure_ascii=False),
                    json.dumps(item.get("questions") or [], ensure_ascii=False),
                    str(item.get("language_verdict") or ""),
                    str(item.get("leadership_signal") or ""),
                    str(item.get("judged_by") or judged_by),
                    str(item.get("judged_at") or ts),
                ),
            )
            saved += 1
        self.conn.commit()
        self.export_judgments_json()
        return saved

    def export_judgments_json(self, path: Path | None = None) -> None:
        target = path or self.judgments_path
        judgments = self.load_judgments()
        ordered = sorted(
            judgments.values(),
            key=lambda x: (-(x.get("willingness") or 0), -(x.get("resume_fit") or 0), x["job_key"]),
        )
        clean = [
            {
                "job_key": x["job_key"],
                "company": x["company"],
                "title": x["title"],
                "willingness": x["willingness"],
                "resume_fit": x["resume_fit"],
                "verdict": x["verdict"],
                "tier": x["tier"],
                "summary": x["summary"],
                "strengths": x["strengths"],
                "gaps": x["gaps"],
                "questions": x["questions"],
                "language_verdict": x["language_verdict"],
                "leadership_signal": x["leadership_signal"],
                "judged_by": x["judged_by"],
                "judged_at": x["judged_at"],
            }
            for x in ordered
        ]
        target.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")

    def dismiss_job(self, job_key: str, reason: str = "") -> bool:
        cur = self.conn.execute(
            "UPDATE jobs SET dismissed=1, dismiss_reason=? WHERE job_key=?",
            (reason, job_key),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def ensure_tracker_file(self, priority_jobs: list[dict[str, Any]], path: Path | None = None) -> dict[str, Any]:
        """Maintain local-only application tracker without overwriting user edits."""
        target = path or self.tracker_path
        existing: dict[str, dict[str, Any]] = {}
        if target.exists():
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except Exception:
                existing = {}
        ts = now_iso()
        for item in priority_jobs:
            jkey = item["job_key"]
            if jkey not in existing:
                existing[jkey] = {
                    "company": item["company"],
                    "title": item["title"],
                    "url": item.get("url", ""),
                    "quadrant": item.get("quadrant", ""),
                    "stage": "待核验",
                    "first_seen": item.get("first_seen", ts),
                    "contact_clue": "",
                    "verified_notes": "",
                    "questions_to_ask": item.get("questions") or [],
                    "feedback": "",
                    "updated_at": ts,
                }
            else:
                existing[jkey]["url"] = item.get("url") or existing[jkey].get("url", "")
        target.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        return existing
