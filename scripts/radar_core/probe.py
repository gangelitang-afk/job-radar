"""Stage 3 helper: Probe a company's public career URL and detect its ATS adapter."""
from __future__ import annotations

import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import MOKA_PATH, PORTAL_ID, portal_config

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _fetch_html(url: str, timeout: int = 12) -> tuple[str, str]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise ValueError("Expected a public HTTP(S) career URL")
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html, */*"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read().decode("utf-8", "replace"), resp.geturl()


def detect_from_url_and_html(url: str, final_url: str, html_text: str) -> dict[str, Any]:
    """Infer ATS type and ready-to-use companies.json config from URL + public HTML."""
    corpus = f"{final_url}\n{url}\n{html_text[:80000]}"
    parsed = urllib.parse.urlparse(final_url or url)
    host = parsed.hostname or ""
    if parsed.scheme not in ("http", "https") or not host or parsed.username is not None:
        raise ValueError("Expected a public HTTP(S) career URL")
    base = f"{parsed.scheme}://{parsed.netloc}"

    if re.search(r"/(?:login|captcha|signin)(?:/|$)", parsed.path, re.I) or re.search(
            r"<title>[^<]*(?:登录|验证码|captcha|sign in|安全验证)", html_text, re.I):
        return {"detected": "auth-gated", "confidence": "high",
                "config": {"entry": url, "adapter": "probe"}, "note": "Access check required. Stop."}

    if host == "zhaopin.meituan.com":
        return {"detected": "meituan", "confidence": "high",
                "config": {"adapter": "meituan", "entry": "https://zhaopin.meituan.com/web/social"},
                "note": "Meituan public social recruitment."}
    if host == "app.mokahr.com":
        moka_entry = final_url or url
    else:
        link = re.search(r'https://app\.mokahr\.com/(?:m/)?(?:social-recruitment|apply)/[\w-]+/\d+\b', html_text)
        moka_entry = link[0] if link else ""
    if moka_entry and MOKA_PATH.match(urllib.parse.urlsplit(moka_entry).path):
        return {"detected": "moka", "confidence": "high",
                "config": portal_config({"entry": moka_entry, "adapter": "moka"}),
                "note": "MokaHR public listings only. Restricted responses stop the search."}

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
    if not m_feishu and (host == "jobs.feishu.cn" or "atsx" in html_text.lower()
                         or "/api/v1/search/job/posts" in html_text):
        m_feishu = re.match(r"(https://[\w.-]+)/([\w-]+)", final_url or url)
    if m_feishu and m_feishu[2] not in ("s", "api", "static", "referral", "login", "captcha") and host != "jobs.bytedance.com":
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
    if host == "jobs.bytedance.com":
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
    m_beisen = re.search(r"(https?://[a-zA-Z0-9.-]+\.zhiye\.com)(?=[/?#\s\x22\x27<>]|$)", corpus, re.I)
    if m_beisen or (PORTAL_ID.search(html_text) and "GetJobAdPageList" in html_text):
        b_base = m_beisen.group(1) if m_beisen else base
        cfg: dict[str, Any] = {
            "entry": final_url or url,
            "adapter": "beisen",
            "base_url": b_base,
        }
        pid_m = PORTAL_ID.search(html_text)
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
        if hkey == host:
            return {
                "detected": adapter,
                "confidence": "high",
                "config": {"entry": final_url or url, "adapter": adapter},
                "note": note,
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
        if re.search(r"HTTP Error (401|403|429)", fetch_error):
            res.update(detected="restricted", config={"adapter": "probe", "entry": url},
                       note="Restricted public page. No automatic queries.")
    return res
