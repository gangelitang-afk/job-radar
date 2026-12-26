"""Read-only anonymous adapters for public official career portals (CN + Global ATS).

Strict safety boundaries:
- Read-only anonymous access to public official career endpoints only.
- Never reads user login cookies/credentials, never submits applications, never uploads resumes.
- Explicit typed health states via radar_core.health; never hides failures as zero-job results.
"""
from __future__ import annotations

import base64
import html
import http.cookiejar
import http.client
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .config import PORTAL_ID, portal_config
from .health import (
    AUTH_FAILED,
    NO_RESULTS,
    OK,
    PARTIAL,
    SCHEMA_DRIFT,
    SKIPPED_UNCONFIGURED,
    SourceOutcome,
    classify_exception,
)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def plain(text: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", text or "")).strip()


def _unescape_js_single_quoted(raw: str) -> str:
    """Safely unescape a JS single-quoted string literal without executing JS."""
    def _rep(m: re.Match[str]) -> str:
        ch = m.group(1)
        if ch == "'":
            return "'"
        if ch == "\\":
            return "\\"
        if ch == "n":
            return "\n"
        if ch == "r":
            return "\r"
        if ch == "t":
            return "\t"
        return ch

    return re.sub(r"\\(.)", _rep, raw)


class HttpSession:
    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        ctx = ssl.create_default_context()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPSHandler(context=ctx),
        )

    def request(
        self,
        url: str,
        *,
        data: bytes | None = None,
        json_body: dict | None = None,
        headers: dict[str, str] | None = None,
        retries: int = 3,
    ) -> tuple[str, str]:
        hdrs = {"User-Agent": UA, "Accept": "application/json, text/html, */*"}
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            hdrs["Content-Type"] = "application/json;charset=UTF-8"
        if headers:
            hdrs.update(headers)
        last_exc: Exception | None = None
        for attempt in range(retries):
            req = urllib.request.Request(url, data=data, headers=hdrs)
            try:
                with self.opener.open(req, timeout=self.timeout) as resp:
                    return resp.read().decode("utf-8", "replace"), resp.geturl()
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code in (400, 401, 403, 404, 405, 429):
                    raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_exc = exc
            if attempt < retries - 1:
                time.sleep(1.0 * (attempt + 1))
        assert last_exc is not None
        raise last_exc


# ---------------------------------------------------------------------------
# Global Public ATS Adapters (Greenhouse / Lever / Ashby)
# ---------------------------------------------------------------------------

def fetch_greenhouse(company: str, board_token: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    url = f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(board_token)}/jobs?content=true"
    raw, _ = s.request(url)
    data = json.loads(raw)
    rows = data.get("jobs") or []
    jobs: list[dict[str, Any]] = []
    for j in rows:
        jid = str(j.get("id") or "")
        loc = (j.get("location") or {}).get("name") or ""
        depts = [d.get("name", "") for d in (j.get("departments") or []) if isinstance(d, dict) and d.get("name")]
        pub = str(j.get("first_published") or j.get("updated_at") or "")[:10]
        jobs.append(
            {
                "id": jid,
                "title": j.get("title") or "",
                "department": " / ".join(depts),
                "description": plain(j.get("content")),
                "requirement": "",
                "locations": [loc] if loc else [],
                "published": pub,
                "posted_date_true": bool(j.get("first_published")),
                "url": j.get("absolute_url") or f"https://boards.greenhouse.io/{board_token}/jobs/{jid}",
            }
        )
    state = OK if jobs else NO_RESULTS
    return SourceOutcome(
        company=company,
        state=state,
        scope=f"Greenhouse 公开职位 API（board={board_token}，全量 {len(jobs)} 岗）",
        raw_count=len(jobs),
        adapter="greenhouse",
    ), jobs


def fetch_lever(company: str, slug: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    url = f"https://api.lever.co/v0/postings/{urllib.parse.quote(slug)}?mode=json"
    raw, _ = s.request(url)
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Lever 接口结构异常")
    jobs: list[dict[str, Any]] = []
    for j in rows:
        jid = str(j.get("id") or "")
        cats = j.get("categories") or {}
        loc = cats.get("location") or ""
        dept = cats.get("team") or cats.get("department") or ""
        lists_txt = "\n".join(
            f"{blk.get('text', '')}\n{plain(blk.get('content'))}"
            for blk in (j.get("lists") or [])
            if isinstance(blk, dict)
        )
        desc = (plain(j.get("descriptionPlain") or j.get("description")) + "\n" + lists_txt).strip()
        created = j.get("createdAt")
        pub = time.strftime("%Y-%m-%d", time.localtime(created / 1000.0)) if isinstance(created, (int, float)) and created > 0 else ""
        jobs.append(
            {
                "id": jid,
                "title": j.get("text") or "",
                "department": dept,
                "description": desc,
                "requirement": plain(j.get("additionalPlain") or j.get("additional")),
                "locations": [loc] if loc else [],
                "published": pub,
                "posted_date_true": bool(pub),
                "url": j.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{jid}",
            }
        )
    state = OK if jobs else NO_RESULTS
    return SourceOutcome(
        company=company,
        state=state,
        scope=f"Lever 公开职位 API（slug={slug}，全量 {len(jobs)} 岗）",
        raw_count=len(jobs),
        adapter="lever",
    ), jobs


def fetch_ashby(company: str, slug: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    url = f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(slug)}"
    raw, _ = s.request(url)
    data = json.loads(raw)
    rows = data.get("jobs") or []
    jobs: list[dict[str, Any]] = []
    for j in rows:
        jid = str(j.get("id") or j.get("jobUrl") or "")
        loc = j.get("location") or ""
        pub = str(j.get("publishedAt") or "")[:10]
        jobs.append(
            {
                "id": jid,
                "title": j.get("title") or "",
                "department": j.get("department") or j.get("team") or "",
                "description": plain(j.get("descriptionPlain") or j.get("descriptionHtml")),
                "requirement": "",
                "locations": [loc] if loc else [],
                "published": pub,
                "posted_date_true": bool(pub),
                "url": j.get("jobUrl") or j.get("applyUrl") or f"https://jobs.ashbyhq.com/{slug}",
            }
        )
    state = OK if jobs else NO_RESULTS
    return SourceOutcome(
        company=company,
        state=state,
        scope=f"Ashby 公开职位 API（slug={slug}，全量 {len(jobs)} 岗）",
        raw_count=len(jobs),
        adapter="ashby",
    ), jobs


# ---------------------------------------------------------------------------
# CN Generic & Official Career Site Adapters
# ---------------------------------------------------------------------------

def _public_json(raw: str) -> dict[str, Any]:
    try:
        obj = json.loads(raw.lstrip("\ufeff"))
    except json.JSONDecodeError:
        if re.search(r"captcha|验证码|安全验证|登录|sign in|access denied", raw, re.I):
            raise ValueError("no-auth: public access check") from None
        raise
    if not isinstance(obj, dict):
        raise ValueError("JSON 结构异常")
    status = str(obj.get("code", obj.get("Code", obj.get("status", "")))).lower()
    msg = str(obj.get("message") or obj.get("msg") or obj.get("Message") or "")
    if status == "429" or re.search(r"too many requests|访问频繁|限流", msg, re.I):
        raise ValueError("429 rate-limited")
    if (status in {"401", "403", "no-auth", "illegal-visit", "unauthorized", "captcha"}
            or obj.get("necromancer") or obj.get("needLogin") or obj.get("captcha")
            or re.search(r"登录|验证码|captcha|forbidden|unauthorized|安全验证", msg, re.I)):
        raise ValueError("no-auth: restricted public response")
    if obj.get("success") is False or status not in ("", "0", "200", "ok", "success", "true"):
        raise ValueError("JSON 业务状态异常")
    return obj


def _pick(row, *keys):
    for key in keys:
        value = row.get(key)
        if value or (isinstance(value, int) and not isinstance(value, bool)):
            return value
    return None


def _text(value):
    if isinstance(value, dict):
        return _text(_pick(value, "name", "Name", "cityName", "address", "label", "text"))
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return plain(str(value))
    return ""


def _names(value):
    values = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(filter(None, map(_text, values))))


def _date(value):
    value = _text(value)
    if value.isdigit():
        try:
            ts = int(value)
            if ts < 1_000_000_000:
                return ""
            return time.strftime("%Y-%m-%d", time.localtime(ts / 1000 if ts >= 10**11 else ts))
        except (ValueError, OverflowError, OSError):
            return ""
    return value[:10] if re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}", value) else ""


def _job(row, kind, entry):
    if not isinstance(row, dict):
        raise ValueError("invalid record")
    if ((kind == "feishu" and str(row.get("channel_online_status")) == "0")
            or (kind == "beisen" and row.get("CategoryId") is not None and str(row["CategoryId"]) != "1")
            or (kind == "moka" and str(row.get("status", "open")).lower() in {"closed", "offline"})):
        return None
    ident = _pick(row, "jobUnionId", "JobAdId", "id", "Id", "jobId", "job_id", "positionId")
    jid = str(ident).strip() if type(ident) in (str, int) else ""
    title = _text(_pick(row, "title", "JobAdName", "name", "jobName", "positionName", "jobTitle"))
    if not jid or not title:
        raise ValueError("missing id or title")
    detail_id = urllib.parse.quote(jid, safe="")
    link = {
        "meituan": f"https://zhaopin.meituan.com/web/position/detail?jobUnionId={detail_id}",
        "feishu": f"{entry}/position/{detail_id}/detail",
        "beisen": entry,
        "moka": f"{entry}#/job/{detail_id}",
    }[kind]
    desc = _text(_pick(row, "description", "jobDuty", "Duty", "jobDescription", "responsibility"))
    req = _text(_pick(row, "requirement", "jobRequirement", "Require", "jobRequirements", "qualification"))
    if kind == "moka" and not req:
        parts = re.split(r"任职要求\s*[：:]", desc, maxsplit=1)
        if len(parts) == 2:
            desc, req = map(str.strip, parts)
    published = _date(_pick(row, "firstPostTime", "publish_time", "publishedAt", "publishTime", "PublishDate"))
    return {
        "id": jid, "title": title, "url": link,
        "description": desc, "requirement": req,
        "locations": _names(_pick(row, "city_list", "cityList", "LocNames", "locations",
                                  "city_info", "cityName", "workCity", "location")),
        "department": " / ".join(_names(_pick(row, "department", "job_category", "OrgName", "departmentName"))),
        "experience": _text(_pick(row, "YearsOfWorking", "workYear", "workExperience")),
        "published": published or _date(_pick(row, "refreshTime", "ChangeDate", "updatedAt")),
        "posted_date_true": bool(published),
    }


def _page(obj, kind):
    data = obj.get("data", obj.get("Data", obj))
    lists = {"meituan": ("list", "jobList", "records", "rows"),
             "feishu": ("job_post_list", "jobPostList"),
             "beisen": ("List", "Rows", "JobAdList", "Items", "list"),
             "moka": ("jobs", "list", "jobList")}
    if isinstance(data, list):
        rows, data = data, {}
    elif isinstance(data, dict):
        rows = next((data[k] for k in lists[kind] if k in data), None)
    else:
        rows = None
    if not isinstance(rows, list):
        raise ValueError("职位列表结构异常")
    total = None
    for container in (data.get("page"), data.get("jobStats"), data, obj):
        if isinstance(container, dict):
            total = next((container[k] for k in ("totalCount", "total", "Count", "Total", "count", "TotalCount")
                          if k in container and container[k] is not None), None)
            if total is not None:
                if not re.fullmatch(r"[0-9]+", str(total)):
                    raise ValueError("分页总量异常")
                total = int(total)
                break
    flags = [container[key] for container in (data.get("page"), data.get("jobStats"), data, obj)
             if isinstance(container, dict) for key in ("has_more", "hasMore")
             if key in container and container[key] is not None]
    more = flags[0] if flags else None
    if any(type(flag) is not bool or flag != more for flag in flags):
        raise ValueError("分页标志异常")
    return rows, total, more


def _collect(company, kind, entry, keywords, page_size, limit, delay, request_page):
    """Advance by raw rows, deduplicate by ID, never retire unseen jobs on incomplete runs."""
    jobs = {}
    issues = set()
    calls = 0
    for keyword in dict.fromkeys(keywords or [""]):
        offset = 0
        seen = set()
        expected = None
        promised = False
        for index in range(limit):
            try:
                if calls:
                    time.sleep(delay)
                calls += 1
                raw, _ = request_page(keyword, index, offset, page_size)
                rows, total, more = _page(_public_json(raw), kind)
            except (ValueError, OSError, http.client.HTTPException) as exc:
                if not jobs:
                    raise
                issues.add(classify_exception(exc))
                return SourceOutcome(company, PARTIAL, f"{kind} 查询中断", len(jobs),
                                     error=", ".join(sorted(issues)), adapter=kind), list(jobs.values())
            if total is not None:
                if expected is not None and total != expected:
                    issues.add("total changed")
                expected = total
            if not rows:
                if promised or more or (expected is not None and offset < expected):
                    issues.add("early empty page")
                break
            promised = more is True
            before = len(seen)
            duplicates = 0
            for row in rows:
                try:
                    job = _job(row, kind, entry)
                except ValueError:
                    issues.add("invalid row")
                    continue
                if job:
                    duplicates += int(job["id"] in seen)
                    seen.add(job["id"])
                    jobs.setdefault(job["id"], job)
            offset += len(rows)
            if duplicates:
                issues.add("overlapping rows")
            if index and len(seen) == before:
                issues.add("repeated page")
                break
            if expected is not None and offset >= expected:
                if more or offset > expected:
                    issues.add("inconsistent total")
                break
            if more is False:
                if expected is not None and offset < expected:
                    issues.add("early end")
                break
            if expected is None and not more and len(rows) < page_size:
                break
        else:
            issues.add("page limit")
    state = PARTIAL if issues else (OK if jobs else NO_RESULTS)
    if "invalid row" in issues and not jobs:
        state = SCHEMA_DRIFT
    return SourceOutcome(company, state, f"{kind} 公开职位查询 {calls} 页", len(jobs),
                         error=", ".join(sorted(issues)), adapter=kind), list(jobs.values())


def fetch_meituan(company, keywords, max_pages_per_kw=6, delay=0.3):
    session = HttpSession()
    base = "https://zhaopin.meituan.com"
    entry = base + "/web/social"

    def query(kw, index, offset, size):
        return session.request(base + "/api/official/job/getJobList", json_body={
            "page": {"pageNo": index + 1, "pageSize": size}, "keywords": kw,
            "jobType": [{"code": "3", "subCode": []}], "cityList": [], "department": [],
            "jfJgList": [], "typeCode": [], "specialCode": [],
        }, headers={"Referer": entry})

    return _collect(company, "meituan", entry, keywords, 20, max_pages_per_kw, delay, query)


def fetch_moka(company, org_id, site_id, keywords, entry=None, max_pages_per_kw=6, delay=0.3):
    session = HttpSession()
    entry = entry or f"https://app.mokahr.com/social-recruitment/{org_id}/{site_id}"

    def query(kw, index, offset, size):
        return session.request("https://app.mokahr.com/api/outer/ats-apply/website/jobs/v2",
                               json_body={"orgId": org_id, "siteId": str(site_id), "keyword": kw,
                                          "limit": size, "offset": offset, "needStat": True, "locale": "zh-CN"},
                               headers={"Referer": entry})

    return _collect(company, "moka", entry, keywords, 20, max_pages_per_kw, delay, query)


def _landing(session, entry):
    page, final = session.request(entry, headers={"Accept": "text/html"})
    if (urllib.parse.urlsplit(final).netloc != urllib.parse.urlsplit(entry).netloc
            or re.search(r"/(login|captcha|signin)(/|$)", urllib.parse.urlsplit(final).path, re.I)
            or re.search(r"<title>[^<]*(登录|验证码|captcha|sign in|安全验证)", page, re.I)):
        raise ValueError("no-auth: public portal unavailable")
    return page


def fetch_feishu(company, base, path, keywords, portal_type=6, max_pages_per_kw=6, delay=0.3, url_path=None):
    session = HttpSession()
    base = base.rstrip("/")
    entry = base + "/" + (url_path or path).strip("/")
    _landing(session, entry)
    headers = {"website-path": path.strip("/"), "Referer": entry}
    raw, _ = session.request(base + "/api/v1/csrf/token", json_body={}, headers=headers.copy())
    data = _public_json(raw).get("data")
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise ValueError("飞书招聘匿名会话不可用")
    headers.update({"x-csrf-token": token, "Portal-Channel": "saas-career",
                    "Portal-Platform": "pc", "Origin": base})

    def query(kw, index, offset, size):
        return session.request(base + "/api/v1/search/job/posts", headers=headers, json_body={
            "keyword": kw, "limit": size, "offset": offset, "portal_type": portal_type,
            "job_category_id_list": [], "location_code_list": [], "subject_id_list": [],
            "recruitment_id_list": [],
        })

    return _collect(company, "feishu", entry, keywords, 20, max_pages_per_kw, delay, query)


def fetch_beisen(company, base_url, keywords, *, portal_id=None, fetch_all=False,
                 max_pages_per_kw=20, delay=0.3, entry=None):
    session = HttpSession()
    base = base_url.rstrip("/")
    if not entry or not entry.startswith(base + "/"):
        entry = base + "/social/jobs"
    if not portal_id and not fetch_all:
        match = PORTAL_ID.search(html.unescape(_landing(session, entry)))
        if not match:
            raise ValueError("北森 PortalId 未找到")
        portal_id = match[1]

    def query(kw, index, offset, size):
        payload = {"PageIndex": index, "PageSize": size, "KeyWords": kw,
                   "SpecialType": 0, "BusinessType": 1}
        if portal_id:
            payload["PortalId"] = portal_id
        else:
            payload["Category"] = ["1"]
        return session.request(base + "/api/JobAd/GetJobAdPageList", json_body=payload,
                               headers={"Referer": entry})

    return _collect(company, "beisen", entry, [""] if fetch_all else keywords,
                    100 if fetch_all else 20, max_pages_per_kw, delay, query)


def fetch_dji(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as exc:
        raise RuntimeError("DJI adapter requires `cryptography` (`pip install cryptography`).") from exc

    s = HttpSession()
    base = "https://apply.careers.dji.com"
    entry = f"{base}/social-recruitment/dji/170070"
    body, _ = s.request(entry, headers={"Accept": "text/html"})
    m = re.search(r'id="init-data"[^>]*value="([^"]*)', body)
    if not m:
        raise ValueError("大疆官网初始化数据缺失")
    init = json.loads(html.unescape(m.group(1)))
    jobs: dict[str, dict[str, Any]] = {}
    totals: dict[str, int] = {}

    for kw in keywords:
        offset = 0
        seen: set[str] = set()
        while True:
            raw, _ = s.request(
                f"{base}/api/outer/ats-apply/website/jobs/v2",
                json_body={
                    "orgId": "dji",
                    "siteId": "170070",
                    "keyword": kw,
                    "limit": 20,
                    "offset": offset,
                    "needStat": True,
                    "locale": "zh-CN",
                },
            )
            data = json.loads(raw)
            if data.get("necromancer"):
                dec = Cipher(
                    algorithms.AES(data["necromancer"].encode("utf-8")),
                    modes.CBC(init["aesIv"].encode("utf-8")),
                ).decryptor()
                dec_raw = dec.update(base64.b64decode(data["data"])) + dec.finalize()
                data = json.loads(dec_raw[: -dec_raw[-1]])
            if data.get("code") != 0:
                raise ValueError("大疆接口返回失败")
            payload = data["data"]
            rows = payload.get("jobs") or []
            total = int((payload.get("jobStats") or {}).get("total") or 0)
            totals[kw] = total
            if not rows:
                break
            for j in rows:
                jid = str(j["id"])
                if jid in seen:
                    raise ValueError("大疆重复分页")
                seen.add(jid)
                if j.get("status") != "open":
                    continue
                desc = plain(j.get("jobDescription"))
                parts = re.split(r"任职要求[：:]", desc, maxsplit=1)
                pub = str(j.get("publishedAt") or "")[:10]
                jobs[jid] = {
                    "id": jid,
                    "title": j.get("title") or "",
                    "department": (j.get("department") or {}).get("name", "") if isinstance(j.get("department"), dict) else "",
                    "description": parts[0].strip(),
                    "requirement": parts[1].strip() if len(parts) > 1 else "",
                    "locations": [x.get("cityName") or x.get("address", "") for x in (j.get("locations") or [])],
                    "published": pub,
                    "posted_date_true": bool(pub),
                    "url": f"{entry}#/job/{jid}",
                }
            offset += len(rows)
            if offset >= total or offset > 5000:
                break
            time.sleep(0.15)
    state = OK if jobs else NO_RESULTS
    scope = f"官方社招门户 {len(keywords)} 关键词分页（命中：{', '.join(f'{k}:{v}' for k, v in totals.items())}）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="dji"), list(jobs.values())


def fetch_tencent(
    company: str,
    keywords: list[str],
    relevance_fn: Callable[[str], bool] | None = None,
) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    base = "https://careers.tencent.com/tencentcareer/api/post/"
    posts: dict[str, dict[str, Any]] = {}
    totals: dict[str, int] = {}
    for kw in keywords:
        page = 1
        received = 0
        seen: set[str] = set()
        while True:
            q = urllib.parse.urlencode(
                {"keyword": kw, "pageIndex": page, "pageSize": 20, "language": "zh-cn", "area": "cn"}
            )
            raw, _ = s.request(base + "Query?" + q, headers={"Referer": "https://careers.tencent.com/"})
            d = json.loads(raw)
            if d.get("Code") != 200:
                raise ValueError("腾讯列表查询失败")
            total = int((d.get("Data") or {}).get("Count") or 0)
            rows = (d.get("Data") or {}).get("Posts") or []
            totals[kw] = total
            if not rows:
                break
            for j in rows:
                pid = str(j["PostId"])
                if pid in seen:
                    continue
                seen.add(pid)
                if j.get("IsValid", True):
                    posts[pid] = j
            received += len(rows)
            if received >= total or page >= 15:
                break
            page += 1
            time.sleep(0.15)

    jobs: list[dict[str, Any]] = []
    for pid, j in posts.items():
        title = j.get("RecruitPostName") or ""
        desc = j.get("Responsibility") or ""
        req = ""
        url = j.get("PostURL") or f"https://careers.tencent.com/jobdesc.html?postId={pid}"
        should_enrich = relevance_fn(title) if relevance_fn else True
        if should_enrich:
            try:
                dq = urllib.parse.urlencode({"postId": pid, "language": "zh-cn"})
                draw, _ = s.request(base + "ByPostId?" + dq, headers={"Referer": "https://careers.tencent.com/"})
                dd = json.loads(draw)
                if dd.get("Code") == 200 and dd.get("Data"):
                    det = dd["Data"]
                    desc = det.get("Responsibility") or desc
                    req = det.get("Requirement") or ""
                    if det.get("ImportantItem"):
                        req = (req + "\n加分项：" + det["ImportantItem"]).strip()
                    url = det.get("PostURL") or url
                time.sleep(0.08)
            except Exception:
                pass
        jobs.append(
            {
                "id": pid,
                "title": title,
                "department": j.get("BGName") or j.get("CategoryName") or "",
                "description": desc,
                "requirement": req,
                "locations": [j.get("LocationName") or ""],
                "experience": j.get("RequireWorkYearsName") or "",
                "published": j.get("LastUpdateTime") or "",
                "posted_date_true": False,
                "url": url,
            }
        )
    state = OK if jobs else NO_RESULTS
    scope = f"官方 {len(keywords)} 关键词查询 + 相关岗自动补抓详情（命中：{', '.join(f'{k}:{v}' for k, v in totals.items())}）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="tencent"), jobs


def fetch_netease(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    jobs: dict[str, dict[str, Any]] = {}
    totals: dict[str, int] = {}
    for kw in keywords:
        page = 1
        while page <= 15:
            raw, _ = s.request(
                "https://hr.163.com/api/hr163/position/queryPage",
                json_body={"currentPage": page, "pageSize": 50, "keyword": kw},
                headers={"Referer": "https://hr.163.com/", "Origin": "https://hr.163.com"},
            )
            d = json.loads(raw)
            if d.get("code") != 200:
                raise ValueError(f"网易查询失败 code={d.get('code')}")
            data = d.get("data") or {}
            rows = data.get("list") or []
            totals[kw] = int(data.get("total") or 0)
            for j in rows:
                jid = str(j["id"])
                pub = str(j.get("updateTime") or "")[:10]
                jobs[jid] = {
                    "id": jid,
                    "title": j.get("name") or "",
                    "department": j.get("firstDepName") or "",
                    "description": j.get("description") or "",
                    "requirement": j.get("requirement") or "",
                    "locations": j.get("workPlaceNameList") or [],
                    "experience": j.get("reqWorkYearsName") or "",
                    "published": pub,
                    "posted_date_true": False,
                    "url": j.get("beeUrl") or f"https://hr.163.com/job-detail.html?id={jid}",
                }
            if page >= int(data.get("pages") or 1) or not rows:
                break
            page += 1
            time.sleep(0.15)
    state = OK if jobs else NO_RESULTS
    scope = f"官方 {len(keywords)} 关键词分页（命中：{', '.join(f'{k}:{v}' for k, v in totals.items())}）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="netease"), list(jobs.values())


def fetch_jd(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    jobs: dict[str, dict[str, Any]] = {}
    totals: dict[str, int] = {}
    for kw in keywords:
        q = {"workCityJson": "[]", "jobTypeJson": "[]", "depTypeJson": "[]", "jobSearch": kw}
        cnt_raw, _ = s.request(
            "https://zhaopin.jd.com/web/job/job_count",
            data=urllib.parse.urlencode(q).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        total = int(json.loads(cnt_raw))
        totals[kw] = total
        received = 0
        page = 1
        while received < total and page <= 25:
            lst_raw, _ = s.request(
                "https://zhaopin.jd.com/web/job/job_list",
                data=urllib.parse.urlencode({**q, "pageIndex": page, "pageSize": 20}).encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            rows = json.loads(lst_raw)
            if not isinstance(rows, list):
                raise ValueError("京东列表结构异常")
            if not rows:
                break
            received += len(rows)
            for j in rows:
                jid = str(j["id"])
                pub = str(j.get("formatPublishTime") or "")[:10]
                jobs[jid] = {
                    "id": jid,
                    "title": j.get("positionNameOpen") or j.get("positionName") or "",
                    "department": j.get("positionDeptName") or "",
                    "description": j.get("workContent") or "",
                    "requirement": j.get("qualification") or "",
                    "locations": [j.get("workCity") or ""],
                    "level": j.get("positionLevel") or "",
                    "published": pub,
                    "posted_date_true": bool(pub),
                    "url": "https://zhaopin.jd.com/web/job/job_info_list/3",
                }
            page += 1
            time.sleep(0.15)
    state = OK if jobs else NO_RESULTS
    scope = f"官方社招 {len(keywords)} 关键词分页（命中：{', '.join(f'{k}:{v}' for k, v in totals.items())}）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="jd"), list(jobs.values())


def fetch_xiaomi(company: str, keywords: list[str], max_pages_per_kw: int = 3) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession(timeout=8)
    jobs: dict[str, dict[str, Any]] = {}
    totals: dict[str, int] = {}
    partial = False
    for kw in keywords:
        page = 1
        seen: set[str] = set()
        while page <= max_pages_per_kw:
            query = urllib.parse.urlencode({"keyword": kw, "cityZhNames": "", "pageSize": 10, "pageNum": page, "type": 1})
            raw, _ = s.request("https://hr.xiaomi.com/website/api/agent/searchJobPage?" + query)
            data = json.loads(raw)
            if data.get("code") != 0 or not isinstance((data.get("data") or {}).get("list"), list):
                raise ValueError("小米接口结构异常")
            d = data["data"]
            total = int(d.get("total") or 0)
            totals[kw] = total
            rows = d["list"]
            if not rows:
                break
            promised = more is True
            before = len(seen)
            for j in rows:
                jid = str(j["id"])
                seen.add(jid)
                pub = str(j.get("publishTime") or "")[:10]
                jobs[jid] = {
                    "id": jid,
                    "title": j.get("title") or "",
                    "department": j.get("levelOneDeptName") or "",
                    "description": j.get("description") or "",
                    "requirement": j.get("requirement") or "",
                    "locations": j.get("cityZhNames") or [],
                    "level": j.get("expectedJobLevel") or "",
                    "published": pub,
                    "posted_date_true": bool(pub),
                    "url": j.get("url") or "",
                }
            if len(seen) >= total or len(seen) == before:
                break
            page += 1
            time.sleep(0.15)
        if len(seen) < totals.get(kw, 0):
            partial = True
    state = PARTIAL if partial else (OK if jobs else NO_RESULTS)
    scope = f"官方社招 {len(keywords)} 关键词分页（命中：{', '.join(f'{k}:{v}' for k, v in totals.items())}）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="xiaomi"), list(jobs.values())


def fetch_byd(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    jobs: dict[str, dict[str, Any]] = {}
    rejected = 0
    for kw in keywords:
        try:
            raw, _ = s.request(
                "https://job.byd.com/portal/api/portal-api/position/queryList",
                json_body={
                    "positionTypeArr": [],
                    "positionProvinceArr": [],
                    "positionCityArr": [],
                    "positionOrgArr": [],
                    "vagueCondition": kw,
                    "searchType": 1,
                    "zpType": "00251",
                    "pageNum": 0,
                    "pageSize": 100,
                },
                headers={"Referer": "https://job.byd.com/", "lang": "zh_CN"},
            )
            d = json.loads(raw)
            if d.get("code") == 0:
                for j in (d.get("data") or {}).get("data") or []:
                    code = str(j.get("positionCode") or "")
                    loc = " ".join(x for x in (j.get("province"), j.get("city")) if x)
                    jobs[code] = {
                        "id": code,
                        "title": j.get("positionName") or "",
                        "department": j.get("orgAliasName") or j.get("fatherOrgAliasName") or "",
                        "description": j.get("detail") or "",
                        "requirement": "",
                        "locations": [loc] if loc else [],
                        "published": str(j.get("createTime") or "")[:10],
                        "posted_date_true": bool(j.get("createTime")),
                        "url": f"https://job.byd.com/portal/pc/#/social/socialPositionDetail?positionCode={code}",
                    }
        except urllib.error.HTTPError as exc:
            if exc.code == 400:
                rejected += 1
            else:
                raise
        time.sleep(0.2)
    state = PARTIAL if rejected and not jobs else (OK if jobs else NO_RESULTS)
    scope = "官方社招关键词接口" + (f"（{rejected}个词被API 400拒绝）" if rejected else "")
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="byd"), list(jobs.values())


def fetch_deepseek(company: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    page, base = s.request("https://talent.deepseek.com/", headers={"Accept": "text/html"})
    paths = re.findall(r'<script[^>]+src="([^"]+)"', page)
    for path in paths:
        js, _ = s.request(urllib.parse.urljoin(base, path))
        match = re.search(r"JSON\.parse\('(\{\"crawledAt\".*?})'\)", js)
        if not match:
            continue
        d = json.loads(_unescape_js_single_quoted(match.group(1)))
        jobs: list[dict[str, Any]] = []
        for j in d.get("jobs") or []:
            jobs.append(
                {
                    "id": str(j["id"]),
                    "title": j.get("title") or "",
                    "locations": j.get("locations") or [],
                    "description": plain(j.get("descriptionHtml")),
                    "requirement": "",
                    "url": j.get("detailUrl") or "https://talent.deepseek.com/",
                }
            )
        return (
            SourceOutcome(
                company=company,
                state=OK if jobs else NO_RESULTS,
                scope=f"官网嵌入全量职位快照（{len(jobs)} 岗）",
                raw_count=len(jobs),
                source_updated=str(d.get("crawledAt") or ""),
                adapter="deepseek",
            ),
            jobs,
        )
    raise ValueError("未找到 DeepSeek 官网嵌入职位数据结构")


def fetch_unitree(company: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    body, base = s.request("https://www.unitree.com/cn/position/", headers={"Accept": "text/html"})
    jobs = []
    for m in re.finditer(r'<a\b[^>]*href="(/cn/position/\d+)"[^>]*>(.*?)</a>', body, re.S):
        content = m.group(2)
        title_m = re.search(r'<p[^>]*class="title"[^>]*>(.*?)</p>', content, re.S)
        if not title_m:
            continue
        text = plain(re.sub(r"<span.*?</span>", "", title_m.group(1), flags=re.S))
        jobs.append(
            {
                "id": m.group(1).rsplit("/", 1)[-1],
                "title": text,
                "description": plain(content),
                "requirement": "",
                "locations": [],
                "url": urllib.parse.urljoin(base, m.group(1)),
            }
        )
    if not jobs:
        raise ValueError("宇树职位结构改变或列表未加载")
    return SourceOutcome(company=company, state=PARTIAL, scope="官网静态首屏岗位", raw_count=len(jobs), adapter="unitree"), jobs


def fetch_huawei(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    base = "https://career.huawei.com/reccampportal/"
    entry = base + "portal5/social-recruitment.html"
    s.request(entry, headers={"Accept": "text/html"})
    headers = {"Referer": entry, "x-csrf-token": ""}
    jobs: dict[str, dict[str, Any]] = {}
    for kw in keywords:
        for page in range(1, 10):
            q = urllib.parse.urlencode(
                {
                    "curPage": page,
                    "pageSize": 20,
                    "jobType": 1,
                    "searchType": 1,
                    "orderBy": "P_COUNT_DESC",
                    "searchText": kw,
                }
            )
            raw, _ = s.request(base + f"services/portal/portalpub/getJob/newHr/page/20/{page}?" + q, headers=headers)
            d = json.loads(raw)
            if "pageVO" not in d or not isinstance(d.get("result"), list):
                raise ValueError("华为公开列表结构异常")
            rows = d["result"]
            total = int((d.get("pageVO") or {}).get("totalRows") or 0)
            for j in rows:
                jid = f"{j['jobId']}:{j.get('dataSource', '')}"
                jobs[jid] = {
                    "id": jid,
                    "title": j.get("jobname") or "",
                    "department": j.get("deptName") or "",
                    "description": j.get("mainBusiness") or "",
                    "requirement": j.get("jobRequire") or "",
                    "locations": [j.get("jobArea") or j.get("jobAddress") or ""],
                    "published": str(j.get("lastUpdateDate") or "")[:10],
                    "url": base
                    + "portal5/social-recruitment-detail.html?"
                    + urllib.parse.urlencode({"jobId": j["jobId"], "dataSource": j.get("dataSource", "")}),
                }
            if len(rows) < 20 or page * 20 >= total:
                break
            time.sleep(0.15)
    state = PARTIAL if len(jobs) < 10 else OK
    scope = f"华为 portal5 社招接口（返回 {len(jobs)} 条；新版前端筛选页建议补充复核）"
    return SourceOutcome(company=company, state=state, scope=scope, raw_count=len(jobs), adapter="huawei"), list(jobs.values())


def fetch_baidu(company: str, keywords: list[str]) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    s = HttpSession()
    jobs: dict[str, dict[str, Any]] = {}
    for kw in keywords:
        raw, _ = s.request(
            "https://talent.baidu.com/httservice/getPostListNew",
            data=urllib.parse.urlencode(
                {"recruitType": "SOCIAL", "pageSize": 50, "keyWord": kw, "curPage": 1, "projectType": ""}
            ).encode("utf-8"),
            headers={"Referer": "https://talent.baidu.com/jobs/social-list", "Content-Type": "application/x-www-form-urlencoded"},
        )
        d = json.loads(raw)
        if d.get("status") == "no-auth":
            return SourceOutcome(
                company=company,
                state=AUTH_FAILED,
                scope="百度接口要求浏览器会话（status=no-auth），遵守规则未绕过",
                error="status=no-auth",
                adapter="baidu",
            ), []
        if d.get("status") != "ok" or not isinstance((d.get("data") or {}).get("list"), list):
            return SourceOutcome(
                company=company,
                state=SCHEMA_DRIFT,
                scope="百度接口返回非预期结构",
                error=str(d.get("status") or "unknown"),
                adapter="baidu",
            ), []
        for j in d["data"]["list"]:
            jid = str(j.get("postId") or j.get("jobId"))
            jobs[jid] = {
                "id": jid,
                "title": j.get("name") or "",
                "description": j.get("workContent") or "",
                "requirement": j.get("serviceCondition") or "",
                "locations": [j.get("workPlace") or ""],
                "published": str(j.get("publishDate") or "")[:10],
                "posted_date_true": bool(j.get("publishDate")),
                "url": "https://talent.baidu.com/jobs/detail/SOCIAL/" + jid,
            }
        time.sleep(0.2)
    return SourceOutcome(company=company, state=OK if jobs else NO_RESULTS, scope="官方社招关键词首页", raw_count=len(jobs), adapter="baidu"), list(jobs.values())


def fetch_probe(company: str, entry: str) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    return (
        SourceOutcome(
            company=company,
            state=SKIPPED_UNCONFIGURED,
            scope="尚未接入职位解析适配器（请运行 probe-ats 侦察或人工抽查官网，不代表无岗位）",
            adapter="probe",
        ),
        [],
    )


def fetch_company(
    company: str,
    cfg: dict[str, Any],
    keywords: list[str],
    *,
    relevance_fn: Callable[[str], bool] | None = None,
) -> tuple[SourceOutcome, list[dict[str, Any]]]:
    kind = str(cfg.get("adapter") or "probe").lower()
    try:
        try:
            cfg = portal_config(cfg)
        except (TypeError, AttributeError, OverflowError, ValueError):
            return SourceOutcome(company, SKIPPED_UNCONFIGURED, "请核对门户地址、站点 ID 和分页参数", adapter=kind), []
        kind = cfg["adapter"]
        if kind == "meituan":
            return fetch_meituan(company, keywords, cfg["max_pages_per_kw"], cfg["delay"])
        if kind == "moka":
            return fetch_moka(company, cfg["org_id"], cfg["site_id"], keywords,
                              cfg["entry"], cfg["max_pages_per_kw"], cfg["delay"])
        if kind == "greenhouse":
            return fetch_greenhouse(company, cfg["board_token"])
        if kind == "lever":
            return fetch_lever(company, cfg["slug"])
        if kind == "ashby":
            return fetch_ashby(company, cfg["slug"])
        if kind == "feishu":
            return fetch_feishu(
                company,
                cfg["base"],
                cfg["path"],
                keywords,
                portal_type=int(cfg.get("portal_type", 6)),
                max_pages_per_kw=int(cfg.get("max_pages_per_kw", 6)),
                delay=float(cfg.get("delay", 0.15)),
                url_path=cfg.get("url_path"),
            )
        if kind == "dji":
            return fetch_dji(company, keywords)
        if kind == "tencent":
            return fetch_tencent(company, keywords, relevance_fn=relevance_fn)
        if kind == "netease":
            return fetch_netease(company, keywords)
        if kind == "jd":
            return fetch_jd(company, keywords)
        if kind == "xiaomi":
            return fetch_xiaomi(company, keywords, max_pages_per_kw=int(cfg.get("max_pages_per_kw", 3)))
        if kind == "beisen":
            return fetch_beisen(
                company,
                cfg["base_url"],
                keywords,
                portal_id=cfg.get("portal_id"),
                fetch_all=cfg.get("fetch_all", False), entry=cfg.get("entry"),
                max_pages_per_kw=cfg["max_pages_per_kw"], delay=cfg["delay"],
            )
        if kind == "byd":
            return fetch_byd(company, keywords)
        if kind == "deepseek":
            return fetch_deepseek(company)
        if kind == "unitree":
            return fetch_unitree(company)
        if kind == "huawei":
            return fetch_huawei(company, keywords)
        if kind == "baidu":
            return fetch_baidu(company, keywords)
        return fetch_probe(company, cfg.get("entry") or "")
    except Exception as exc:
        state = classify_exception(exc)
        return (
            SourceOutcome(
                company=company,
                state=state,
                scope=f"抓取失败（{state}），历史快照保留供参考",
                error=f"{type(exc).__name__}: {exc}"[:260],
                adapter=kind,
            ),
            [],
        )
