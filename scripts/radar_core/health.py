"""Typed source health diagnostics and remediation hints."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.error import HTTPError

OK = "ok"
NO_RESULTS = "no-results"
PARTIAL = "partial"
RATE_LIMITED = "rate-limited"
AUTH_FAILED = "auth-failed"
SCHEMA_DRIFT = "schema-drift"
TIMEOUT = "timeout"
UNREACHABLE = "unreachable"
SKIPPED_UNCONFIGURED = "skipped-unconfigured"
NEVER_FETCHED = "never-fetched"
ERROR = "error"

STATE_LABELS = {
    OK: "正常获取",
    NO_RESULTS: "接口正常·零匹配",
    PARTIAL: "部分覆盖",
    RATE_LIMITED: "触发限流(429)",
    AUTH_FAILED: "需会话/鉴权",
    SCHEMA_DRIFT: "接口结构变更",
    TIMEOUT: "请求超时",
    UNREACHABLE: "网络/入口不可达",
    SKIPPED_UNCONFIGURED: "待接入解析器",
    NEVER_FETCHED: "尚未抓取",
    ERROR: "未知错误",
}

REMEDIATIONS = {
    OK: "无需处理",
    NO_RESULTS: "核对 search_keywords 是否过窄或公司暂未放岗",
    PARTIAL: "检查分页上限或官网额外筛选条件",
    RATE_LIMITED: "降低 --workers 并发或延长退避间隔后单跑 --only 复核",
    AUTH_FAILED: "接口要求登录态或人机校验；请人工浏览器查看，不绕过访问控制",
    SCHEMA_DRIFT: "官网字段/HTML结构有变化，需更新对应适配器或运行 probe-ats 复查",
    TIMEOUT: "网络抖动或站点较慢，延后单独复跑 --only",
    UNREACHABLE: "核对官方最新招聘域名与重定向链",
    SKIPPED_UNCONFIGURED: "运行 probe-ats 侦察其 ATS 类型并补齐 companies.json 配置",
    NEVER_FETCHED: "已配置适配器，运行 fetch 开始首次抓取",
    ERROR: "查看 error 详情定位异常",
}

FAILURE_PRIORITY = {
    SCHEMA_DRIFT: 0,
    RATE_LIMITED: 1,
    AUTH_FAILED: 2,
    PARTIAL: 3,
    TIMEOUT: 4,
    UNREACHABLE: 5,
    ERROR: 6,
    SKIPPED_UNCONFIGURED: 7,
    NEVER_FETCHED: 8,
    NO_RESULTS: 9,
    OK: 10,
}


@dataclass
class SourceOutcome:
    company: str
    state: str
    scope: str = ""
    raw_count: int = 0
    relevant_count: int = 0
    error: str = ""
    source_updated: str = ""
    adapter: str = ""

    @property
    def label(self) -> str:
        return STATE_LABELS.get(self.state, self.state)

    @property
    def remediation(self) -> str:
        return REMEDIATIONS.get(self.state, "")

    @property
    def usable(self) -> bool:
        return self.state in (OK, NO_RESULTS, PARTIAL)


def classify_exception(exc: Exception) -> str:
    """Map an adapter exception to a typed health state."""
    if isinstance(exc, HTTPError):
        if exc.code in (408, 504):
            return TIMEOUT
        if exc.code == 429:
            return RATE_LIMITED
        if exc.code in (401, 403):
            return AUTH_FAILED
        return UNREACHABLE if exc.code in (404, 405) or exc.code >= 500 else ERROR
    msg = f"{type(exc).__name__}: {exc}".lower()
    if "429" in msg or "too many requests" in msg or "rate-limit" in msg:
        return RATE_LIMITED
    if "401" in msg or "403" in msg or "no-auth" in msg or "illegal-visit" in msg or "会话" in msg:
        return AUTH_FAILED
    if "timeout" in msg or "timed out" in msg:
        return TIMEOUT
    if (
        "json" in msg
        or "escape" in msg
        or "结构" in msg
        or "portalid" in msg
        or "未找到预期" in msg
        or "分页" in msg
        or "keyerror" in msg
    ):
        return SCHEMA_DRIFT
    if (
        "urlerror" in msg
        or "connection" in msg
        or "incompleteread" in msg
        or "dns" in msg
        or "getaddrinfo" in msg
        or "404" in msg
        or "405" in msg
    ):
        return UNREACHABLE
    return ERROR
