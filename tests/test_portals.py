import json
from urllib.error import HTTPError

import pytest

from radar_core import adapters
from radar_core.config import load_ats_catalog, portal_config
from radar_core.probe import detect_from_url_and_html, probe_company_ats


@pytest.fixture
def serve(monkeypatch):
    def install(*pages):
        calls = []
        responses = iter(pages)

        def request(self, url, **opts):
            calls.append((url, opts))
            reply = next(responses, None)
            if reply is None:
                pytest.fail("Unexpected extra request")
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply), url
        monkeypatch.setattr(adapters.HttpSession, "request", request)
        return calls
    return install


def fetch(adapter="meituan", kws=None, **cfg):
    return adapters.fetch_company("Demo", {"adapter": adapter, "delay": 0, **cfg}, kws or ["AI"])


def board(*rows, total=None):
    return {"code": 0, "data": {"list": list(rows), "page": {"totalCount": total}}}


def test_meituan_nested_page_and_keyword_dedup(serve):
    one = {"jobUnionId": "A/B", "name": "开发", "jobDuty": "<p>合成</p>", "jobRequirement": "AI",
           "cityList": [{"name": "示例城"}], "department": [{"name": "研发"}], "refreshTime": "2026-06-02"}
    two = {"id": 2, "title": "B"}
    calls = serve(board(one, total="2"), board(two, total=2), board(one, total=1))
    state, jobs = fetch(kws=["AI", "AI", "ML"])
    assert state.state == "ok" and len(jobs) == 2
    body = [o["json_body"] for _, o in calls]
    assert [b["page"]["pageNo"] for b in body] == [1, 2, 1]
    assert body[0]["jobType"][0]["code"] == "3"
    assert [b["keywords"] for b in body] == ["AI", "AI", "ML"]
    assert jobs[0]["description"] == "合成" and jobs[0]["locations"] == ["示例城"]
    assert jobs[0]["department"] == "研发" and not jobs[0]["posted_date_true"]
    assert jobs[0]["url"].endswith("A%2FB")


def test_atsx(serve):
    calls = serve("<html>", {"data": {"token": "mock"}},
                  {"code": 0, "data": {"count": 3, "job_post_list": [
                      {"id": 1, "title": "开发", "city_info": {"name": "甲"}, "publish_time": 1700000000000},
                      {"id": 3, "title": "下线", "channel_online_status": 0}]}},
                  {"data": {"count": 3, "job_post_list": [{"id": 2, "title": "测试", "city_list": ["乙"]}]}})
    out, jobs = fetch("atsx", base="https://demo.jobs.feishu.cn", path="social", url_path="experienced")
    assert out.state == "ok" and len(jobs) == 2
    assert calls[-1][1]["json_body"]["offset"] == 2
    assert calls[-1][1]["headers"]["website-path"] == "social"
    assert jobs[0]["published"].startswith("2023") and jobs[1]["locations"] == ["乙"]
    assert jobs[0]["url"].endswith("/experienced/position/1/detail")


def test_beisen_public_portal(serve):
    calls = serve('{&quot;PortalId&quot; : 123}', {"Code": 200, "Data": {"List": [
        {"JobAdId": 7, "JobAdName": "测试", "LocNames": "甲", "Duty": "<div>工作</div>"},
        {"Id": 9, "JobAdName": "过滤", "CategoryId": 2}], "Count": 2}})
    out, jobs = fetch("beisen", entry="https://demo.zhiye.com/jobs")
    assert out.state == "ok" and len(jobs) == 1 and jobs[0]["locations"] == ["甲"]
    assert calls[-1][1]["json_body"]["PortalId"] == "123"
    assert calls[-1][1]["json_body"]["PageIndex"] == 0


def test_beisen_fetch_all(serve):
    calls = serve({"Code": 200, "Data": [], "Count": 0})
    assert fetch("beisen", base_url="https://demo.zhiye.com", fetch_all=True)[0].state == "no-results"
    assert calls[0][1]["json_body"]["KeyWords"] == ""


def test_moka(serve):
    calls = serve({"code": 0, "data": {"jobs": [
        {"id": 8, "title": "例", "locations": [{"cityName": "甲"}, None], "jobDescription": "工作 任职要求：沟通"},
        {"id": 7, "title": "例", "status": "closed"}], "jobStats": {"total": 2}}})
    state, jobs = fetch("mokahr", entry="https://app.mokahr.com/social-recruitment/demo/123")
    assert state.state == "ok" and len(jobs) == 1 and jobs[0]["requirement"] == "沟通"
    assert calls[0][1]["json_body"]["siteId"] == "123"
    assert calls[0][0].endswith("/website/jobs/v2") and jobs[0]["url"].endswith("#/job/8")


@pytest.mark.parametrize("reply,state", [
    ({"code": 403}, "auth-failed"), ({"code": 429}, "rate-limited"),
    ({"success": False, "data": {"list": []}}, "schema-drift"),
    ({"data": {}}, "schema-drift"), (board({"name": "无 ID"}), "schema-drift"),
    ("<html>验证码</html>", "auth-failed"), ("not json", "schema-drift"),
    (TimeoutError(), "timeout"), (board(total=0), "no-results"),
    (HTTPError("https://example.invalid", 403, "Forbidden", {}, None), "auth-failed"),
    (board(total="broken"), "schema-drift"),
])
def test_health(reply, state, serve):
    calls = serve(reply)
    out, jobs = fetch()
    assert (out.state, jobs, len(calls)) == (state, [], 1)


@pytest.mark.parametrize("tail", [TimeoutError(), {"code": 429}, board(total=3),
                                  board({"id": 1, "title": "A"}, total=3), "bad json"])
def test_partial_snapshot(serve, tail):
    serve(board({"id": 1, "title": "A"}, total=3), tail)
    out, jobs = fetch()
    assert out.state == "partial" and len(jobs) == 1 and out.error


def test_limit_and_missing_total(serve):
    rows = [{"id": n, "title": "T"} for n in range(20)]
    serve(board(*rows))
    assert fetch(max_pages_per_kw=1)[0].state == "partial"
    serve(board(*rows), board())
    assert fetch()[0].state == "ok"
    serve(board(None, {"id": 5, "title": "X", "department": [], "publishTime": 10**30}))
    assert fetch()[0].state == "partial"


def test_gate_and_bad_config(serve):
    calls = serve("<title>安全验证</title>")
    assert fetch("feishu", entry="https://test.jobs.feishu.cn/index")[0].state == "auth-failed"
    assert len(calls) == 1
    assert fetch("moka", org_id="demo")[0].state == "skipped-unconfigured"
    assert fetch(max_pages_per_kw=-1)[0].state == "skipped-unconfigured"
    serve({"necromancer": True, "data": "opaque"})
    assert fetch("moka", org_id="demo", site_id="2")[0].state == "auth-failed"


@pytest.mark.parametrize("url,kind", [
    ("https://zhaopin.meituan.com/web/social", "meituan"),
    ("https://zhaopin.meituan.com.invalid/", "probe"),
    ("https://demo.jobs.feishu.cn/index/position/list", "feishu"),
    ("https://demo.jobs.feishu.cn/s/short", "probe"),
    ("https://demo.zhiye.com/jobs", "beisen"),
    ("https://demo.zhiye.com.invalid/jobs", "probe"),
    ("https://app.mokahr.com/social-recruitment/acme/123#/job/1", "moka"),
    ("https://app.mokahr.com/social-recruitment/acme", "probe"),
])
def test_probe(url, kind):
    cfg = probe_company_ats(url, fetch_html=False)["config"]
    assert portal_config(cfg)["adapter"] == kind


def test_custom_and_catalog():
    url = "https://careers.example.invalid/social"
    assert detect_from_url_and_html(url, url, "/api/v1/search/job/posts")["config"]["path"] == "social"
    assert detect_from_url_and_html(url, url, 'GetJobAdPageList "PortalId":"123"')["config"]["portal_id"] == "123"
    assert {"meituan", "moka", "beisen", "feishu"} <= {portal_config(c)["adapter"] for c in load_ats_catalog().values()}


def test_overlap_and_redirect(serve):
    row = {"id": 2, "title": "Mock"}
    serve(board(row, total=3), board(row, {"id": 4, "title": "B"}, total=3))
    out, jobs = fetch()
    assert out.state == "partial" and len(jobs) == 2
    config = detect_from_url_and_html("https://demo.jobs.feishu.cn/s/mock",
                                      "https://demo.jobs.feishu.cn/index", "")["config"]
    assert config["path"] == "index"


def test_invalid_urls_and_restricted_probe():
    with pytest.raises(ValueError):
        probe_company_ats("file:///example.invalid/fixture", fetch_html=False)
    url = "https://app.mokahr.com/social-recruitment/demo/123"
    assert detect_from_url_and_html(url, url, "<title>登录</title>")["config"]["adapter"] == "probe"


@pytest.mark.parametrize("status,expected", [(408, "timeout"), (429, "rate-limited"),
                                               (503, "unreachable"), (504, "timeout")])
def test_http_status(serve, status, expected):
    serve(HTTPError("https://example.invalid", status, "mock", {}, None))
    assert fetch()[0].state == expected


def test_nested_more_requires_next_page(serve):
    first = board({"id": 1, "title": "A"})
    first["data"]["page"]["hasMore"] = True
    calls = serve(first, board())
    out, jobs = fetch()
    assert len(calls) == 2 and out.state == "partial" and len(jobs) == 1


def test_outer_more_and_list_payload(serve):
    calls = serve({"data": [{"id": 0, "title": "A"}], "has_more": True},
                  {"data": [{"id": 1, "title": "B"}], "has_more": False})
    out, jobs = fetch()
    assert len(calls) == len(jobs) == 2 and out.state == "ok"


def test_early_overlap_and_missing_total(serve):
    row = {"id": 0, "title": "A"}
    serve(board(row, row, total=3), board({"id": 1, "title": "B"}, total=3))
    out, jobs = fetch()
    assert out.state == "partial" and len(jobs) == 2
    serve(board(row, row))
    assert fetch()[0].state == "partial"


@pytest.mark.parametrize("flag", [0, "false", []])
def test_invalid_nested_more(serve, flag):
    page = board()
    page["data"]["page"]["hasMore"] = flag
    serve(page)
    assert fetch()[0].state == "schema-drift"


@pytest.mark.parametrize("total", [False, "", []])
def test_malformed_total_is_not_zero(serve, total):
    serve(board(total=total))
    assert fetch()[0].state == "schema-drift"
