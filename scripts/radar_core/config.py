"""Workspace configuration loader for profile.json, companies.json, and ATS catalog."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
REFERENCES_DIR = SKILL_ROOT / "references"
EXAMPLES_DIR = SKILL_ROOT / "examples"
ATS_CATALOG_PATH = REFERENCES_DIR / "ats-catalog.json"

DEFAULT_PROFILE: dict[str, Any] = {
    "schema_version": "1.0",
    "candidate": {
        "alias": "Candidate",
        "target_role_family": "Target Function",
        "years_experience": 6,
        "summary": "",
        "boundaries": [
            "Do not fabricate unverified qualifications, languages, or headcount.",
            "Treat missing JD details as to-be-verified instead of assumed.",
        ],
    },
    "search_keywords": [],
    "title_rules": {
        "positive_terms": [],
        "hard_exclude_terms": [
            "实习", "校招", "应届", "管培", "实习生", "intern", "trainee", "campus",
        ],
        "adjacent_terms": [],
        "adjacent_exceptions": [],
        "senior_terms": [
            "总监", "负责人", "资深", "首席", "合伙人", "总经理", "VP",
            "director", "head of", "principal", "chief", "staff",
        ],
        "mid_terms": [
            "高级", "专家", "经理", "主管", "lead", "senior", "manager",
        ],
        "lower_terms": [
            "实习", "校招", "应届", "初级", "助理", "专员", "管培",
            "intern", "trainee", "junior", "assistant",
        ],
    },
    "willingness_rules": {
        "tier_scores": {"1": 20, "2": 17, "3": 13},
        "preferred_locations": [],
        "location_mismatch_penalty": 0,
        "language_hard_penalty": 0,
    },
    "fit_rules": {
        "domain_groups": [],
        "capability_groups": [],
        "gap_triggers": [],
        "short_jd_min_chars": 120,
    },
    "quadrant_thresholds": {
        "willingness_high": 75,
        "fit_high": 75,
    },
    "signal_buckets": [],
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def load_ats_catalog() -> dict[str, dict[str, Any]]:
    if not ATS_CATALOG_PATH.exists():
        return {}
    raw = json.loads(ATS_CATALOG_PATH.read_text(encoding="utf-8"))
    return raw.get("companies") or {}


@dataclass
class RadarWorkspace:
    data_dir: Path
    profile_path: Path
    companies_path: Path
    db_path: Path
    judgments_path: Path
    tracker_path: Path
    nominations_path: Path
    profile: dict[str, Any]
    companies: dict[str, dict[str, Any]]

    @property
    def search_keywords(self) -> list[str]:
        kws = [str(k).strip() for k in (self.profile.get("search_keywords") or []) if str(k).strip()]
        if kws:
            return kws
        pos = self.profile.get("title_rules", {}).get("positive_terms") or []
        return [str(k).strip() for k in pos[:5] if str(k).strip()]


def load_workspace(data_dir: str | Path) -> RadarWorkspace:
    root = Path(data_dir).resolve()
    profile_path = root / "profile.json"
    companies_path = root / "companies.json"

    if not profile_path.exists():
        raise FileNotFoundError(
            f"Missing {profile_path}. Run `job_radar_cli.py init --data-dir \"{root}\"` first."
        )
    if not companies_path.exists():
        raise FileNotFoundError(
            f"Missing {companies_path}. Run `job_radar_cli.py init --data-dir \"{root}\"` first."
        )

    raw_profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile = _deep_merge(DEFAULT_PROFILE, raw_profile)

    raw_companies = json.loads(companies_path.read_text(encoding="utf-8"))
    companies = raw_companies.get("companies") if isinstance(raw_companies, dict) and "companies" in raw_companies else raw_companies
    if not isinstance(companies, dict):
        raise ValueError(f"{companies_path} must contain a JSON object mapping company name -> config.")

    normalized_companies: dict[str, dict[str, Any]] = {}
    for name, cfg in companies.items():
        if not isinstance(cfg, dict):
            continue
        item = dict(cfg)
        item.setdefault("tier", 2)
        item.setdefault("adapter", "probe")
        item.setdefault("entry", "")
        normalized_companies[str(name)] = item

    return RadarWorkspace(
        data_dir=root,
        profile_path=profile_path,
        companies_path=companies_path,
        db_path=root / "job_radar.db",
        judgments_path=root / "judgments.json",
        tracker_path=root / "pipeline_tracker.json",
        nominations_path=root / "nominations.json",
        profile=profile,
        companies=normalized_companies,
    )
