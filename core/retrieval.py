"""检索工具层（V2.7 策略3）：后端无关的搜索客户端。

定位：纯工具层（httpx + 缓存 + 重试），**不是 Agent**——不进 AGENT_REGISTRY、
不参与 pipeline 编排；生产接入（MarketAgent/选题链路是否调用）仍冻结，
等项目负责人决策（V2.6 A+ 收敛的"检索供给链"瓶颈的基建前置）。

设计边界：
- 只做通用 web 搜索与结果解析；不做页面正文抓取（V2.8 再议）
- 缓存：进程内 dict（TTL），同一 (backend, query) 命中直接返回，不重复请求
- 重试：连接错误/超时/429/5xx 指数退避，最多 config.retrieval.max_retries 次
- HTML 解析用正则（与 data/v26r_backend_probe.py 同源），不引入 bs4
- 测试通过注入 httpx.MockTransport 走假网络，零真实请求
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

DEFAULT_CONFIG = {
    "backend": "ddg",
    "timeout": 12.0,
    "max_retries": 2,
    "retry_base_delay": 1.5,
    "cache_ttl": 3600.0,
    "max_results": 10,
}


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    backend: str = ""
    cached: bool = False


@dataclass
class _CacheEntry:
    results: list[SearchResult]
    stored_at: float = field(default_factory=time.monotonic)


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


# ---- 各后端：请求构造 + 结果解析（与 v26r 探针同源的正则） ----

def _request_ddg(client: httpx.Client, query: str) -> httpx.Response:
    return client.post("https://html.duckduckgo.com/html/", data={"q": query})


def _parse_ddg(text: str) -> list[tuple[str, str]]:
    return re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', text)


def _request_bing(client: httpx.Client, query: str) -> httpx.Response:
    return client.get("https://cn.bing.com/search", params={"q": query})


def _parse_bing(text: str) -> list[tuple[str, str]]:
    return re.findall(r'<h2><a href="([^"]+)"[^>]*>(.*?)</a></h2>', text)


def _request_baidu(client: httpx.Client, query: str) -> httpx.Response:
    return client.get("https://www.baidu.com/s", params={"wd": query})


def _parse_baidu(text: str) -> list[tuple[str, str]]:
    return re.findall(r'<h3[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', text)


def _request_fanqie(client: httpx.Client, query: str) -> httpx.Response:
    return client.get(
        "https://fanqienovel.com/api/author/search/search_book/v1",
        params={"query": query, "page": 0, "limit": 10, "query_type": 0},
    )


def _parse_fanqie(text: str) -> list[tuple[str, str]]:
    """番茄作者端 API 返回 JSON：data.book_list[].title / book_id。"""
    import json as _json
    try:
        payload = _json.loads(text)
    except (ValueError, TypeError):
        return []
    out = []
    for item in (payload.get("data") or {}).get("book_list") or []:
        title = str(item.get("title") or "").strip()
        book_id = str(item.get("book_id") or "").strip()
        if title and book_id:
            out.append((f"https://fanqienovel.com/page/{book_id}", title))
    return out


BACKENDS = {
    "ddg": (_request_ddg, _parse_ddg),
    "bing": (_request_bing, _parse_bing),
    "baidu": (_request_baidu, _parse_baidu),
    "fanqie_author": (_request_fanqie, _parse_fanqie),
}

_RETRY_STATUS = {429, 500, 502, 503, 504}


class RetrievalClient:
    """后端无关搜索客户端（工具层）。config 取 config.yaml 的 retrieval 节。"""

    def __init__(self, config: dict | None = None, transport: httpx.BaseTransport | None = None):
        cfg = {**DEFAULT_CONFIG, **(config or {})}
        self.backend = cfg["backend"]
        self.timeout = float(cfg["timeout"])
        self.max_retries = int(cfg["max_retries"])
        self.retry_base_delay = float(cfg["retry_base_delay"])
        self.cache_ttl = float(cfg["cache_ttl"])
        self.max_results = int(cfg["max_results"])
        self._cache: dict[tuple[str, str], _CacheEntry] = {}
        self._transport = transport
        self.request_count = 0
        self.retry_count = 0

    def _client(self) -> httpx.Client:
        kwargs = {"follow_redirects": True, "timeout": self.timeout,
                  "headers": {"User-Agent": UA}}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def search(self, query: str, backend: str | None = None) -> list[SearchResult]:
        """搜索并返回去标签后的结果。命中缓存时不发请求（cached=True）。"""
        backend = backend or self.backend
        if backend not in BACKENDS:
            raise ValueError(f"未知检索后端 {backend}（可选: {', '.join(BACKENDS)}）")

        key = (backend, query)
        entry = self._cache.get(key)
        if entry is not None and time.monotonic() - entry.stored_at < self.cache_ttl:
            return [SearchResult(r.title, r.url, r.snippet, r.backend, cached=True)
                    for r in entry.results]

        request_fn, parse_fn = BACKENDS[backend]
        text = self._fetch(request_fn, query)
        results = [
            SearchResult(title=_strip_tags(title), url=url, backend=backend)
            for url, title in parse_fn(text)
        ][: self.max_results]
        self._cache[key] = _CacheEntry(results)
        return results

    def _fetch(self, request_fn, query: str) -> str:
        last_error: Exception | None = None
        with self._client() as client:
            for attempt in range(self.max_retries + 1):
                try:
                    self.request_count += 1
                    response = request_fn(client, query)
                    if response.status_code in _RETRY_STATUS:
                        last_error = httpx.HTTPStatusError(
                            f"HTTP {response.status_code}",
                            request=response.request, response=response)
                        raise last_error
                    response.raise_for_status()
                    return response.text
                except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        self.retry_count += 1
                        time.sleep(self.retry_base_delay * (2 ** attempt))
        raise RuntimeError(f"检索请求失败（已重试 {self.max_retries} 次）: {last_error}")
