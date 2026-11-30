"""Stage 3 helper: Probe a company's public career URL and detect its ATS adapter."""
from __future__ import annotations

import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _fetch_html(url: str, timeout: int = 12) -> tuple[str, str]:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html, */*"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read().decode("utf-8", "replace"), resp.geturl()


def detect_from_url_and_html(url: str, final_url: str, html_text: str) -> dict[str, Any]:
    """Infer ATS type and ready-to-use companies.json config from URL + public HTML."""
    corpus = f"{url}\n{final_url}\n{html_text[:80000]}"
    parsed = urllib.parse.urlparse(final_url or url)
    host = parsed.netloc.lower()
    base = f"{parsed.scheme}://{parsed.netloc}"

    # 1. Greenhouse
    m = re.search(r"https?://(?:job-)?boards(?:\.eu)?\.greenhouse\.io/([a-zA-Z0-9_-]+)", corpus, re.I)
    if m or "boards-api.greenhouse.io" in corpus:
        token = m.group(1) if m else ""
        if token:
            return {
                "detected": "greenhouse",
                "confidence": "high",
                "config": {
                    "entry": final_url or url,
                    "adapter": "greenhouse",
                    "board_token": token,
                },
                "note": f"Detected Greenhouse board token `{token}`.",
            }

    # 2. Lever
    m = re.search(r"https?://jobs(?:\.eu)?\.lever\.co/([a-zA-Z0-9_-]+)", corpus, re.I)
    if m:
        slug = m.group(1)
        return {
            "detected": "lever",
            "confidence": "high",
            "config": {
                "entry": final_url or url,
                "adapter": "lever",
                "slug": slug,
            },
            "note": f"Detected Lever company slug `{slug}`.",
        }

    # 3. Ashby
    m = re.search(r"https?://jobs\.ashbyhq\.com/([a-zA-Z0-9._-]+)", corpus, re.I)
    if m:
        slug = m.group(1)
        return {
            "detected": "ashby",
            "confidence": "high",
            "config": {
                "entry": final_url or url,
                "adapter": "ashby",
                "slug": slug,
            },
            "note": f"Detected Ashby job board `{slug}`.",
        }

    # 4. Feishu / ByteDance ATSX
    m_feishu = re.search(r"(https?://[a-zA-Z0-9.-]+\.jobs\.feishu\.cn)/([a-zA-Z0-9_-]+)", corpus, re.I)
    if m_feishu:
        fbase, fpath = m_feishu.group(1), m_feishu.group(2)
        return {
            "detected": "feishu",
            "confidence": "high",
            "config": {
                "entry": final_url or f"{fbase}/{fpath}",
                "adapter": "feishu",
                "base": fbase,
                "path": fpath,
                "portal_type": 6,
            },
            "note": f"Detected Feishu ATSX portal `{fbase}/{fpath}` (portal_type=6 by default).",
        }
    if "jobs.bytedance.com" in host:
        return {
            "detected": "feishu",
            "confidence": "high",
            "config": {
                "entry": "https://jobs.bytedance.com/experienced",
                "adapter": "feishu",
                "base": "https://jobs.bytedance.com",
                "path": "society",
                "url_path": "experienced",
                "portal_type": 2,
            },
            "note": "Detected ByteDance ATSX portal (`website-path=society`, `url_path=experienced`, `portal_type=2`).",
        }

    # 5. Beisen / zhiye.com
    m_beisen = re.search(r"(https?://[a-zA-Z0-9.-]+\.zhiye\.com)", corpus, re.I)
    if m_beisen or ("PortalId" in html_text and "GetJobAdPageList" in html_text):
        b_base = m_beisen.group(1) if m_beisen else base
        cfg: dict[str, Any] = {
            "entry": final_url or url,
            "adapter": "beisen",
            "base_url": b_base,
        }
        pid_m = re.search(r'"PortalId"\s*:\s*"([^"]+)"', html_text)
        if pid_m:
            cfg["portal_id"] = pid_m.group(1)
        return {
            "detected": "beisen",
            "confidence": "high",
            "config": cfg,
            "note": f"Detected Beisen/zhiye portal `{b_base}`.",
        }

    # 6. Well-known CN direct portals
    known_hosts = {
        "careers.tencent.com": ("tencent", "Detected Tencent Careers public API."),
        "careers.dji.com": ("dji", "Detected DJI Careers public API (requires `cryptography`)."),
        "apply.careers.dji.com": ("dji", "Detected DJI Careers public API (requires `cryptography`)."),
        "hr.163.com": ("netease", "Detected NetEase HR public API."),
        "zhaopin.jd.com": ("jd", "Detected JD Recruitment public API."),
        "hr.xiaomi.com": ("xiaomi", "Detected Xiaomi Careers public API."),
        "job.byd.com": ("byd", "Detected BYD Careers public API."),
        "talent.deepseek.com": ("deepseek", "Detected DeepSeek embedded snapshot portal."),
        "www.unitree.com": ("unitree", "Detected Unitree static HTML careers list."),
        "career.huawei.com": ("huawei", "Detected Huawei social recruitment portal."),
        "talent.baidu.com": ("baidu", "Detected Baidu portal (may require browser session -> auth-failed)."),
    }
    for hkey, (adapter, note) in known_hosts.items():
        if hkey in host:
            return {
                "detected": adapter,
                "confidence": "high",
                "config": {"entry": final_url or url, "adapter": adapter},
                "note": note,
            }

    # 7. Moka (detected for visibility, flagged as probe until siteId/orgId is verified)
    m_moka = re.search(r"https?://app\.mokahr\.com/(?:social-recruitment|apply)/([a-zA-Z0-9_-]+)/(\d+)", corpus, re.I)
    if m_moka or "mokahr.com" in corpus:
        org = m_moka.group(1) if m_moka else "unknown"
        site_id = m_moka.group(2) if m_moka else "unknown"
        return {
            "detected": "moka-unconfigured",
            "confidence": "medium",
            "config": {"entry": final_url or url, "adapter": "probe"},
            "note": f"Detected MokaHR portal (org={org}, siteId={site_id}). Kept as `probe` until public endpoint is confirmed.",
        }

    return {
        "detected": "unknown",
        "confidence": "low",
        "config": {"entry": final_url or url, "adapter": "probe"},
        "note": "No standard public ATS signature detected in initial HTML; kept as `probe` (inspect network XHR in browser if Tier 1).",
    }


def probe_company_ats(url: str, *, fetch_html: bool = True, timeout: int = 12) -> dict[str, Any]:
    """Probe an official career site URL (read-only anonymous GET) to recommend an adapter config."""
    html_text = ""
    final_url = url
    fetch_error = ""
    if fetch_html:
        try:
            html_text, final_url = _fetch_html(url, timeout=timeout)
        except Exception as exc:
            fetch_error = f"{type(exc).__name__}: {exc}"
    res = detect_from_url_and_html(url, final_url, html_text)
    res["input_url"] = url
    res["final_url"] = final_url
    if fetch_error:
        res["fetch_error"] = fetch_error
    return res
