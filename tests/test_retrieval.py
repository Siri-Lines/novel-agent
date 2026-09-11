"""V2.7 策略3 检索工具层测试（httpx.MockTransport 假网络，零真实请求、零 API）。

覆盖：各后端解析 / 缓存命中 / 重试与最终失败 / 未知后端 / 结果截断。
"""
import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.retrieval import RetrievalClient

FAST = {"retry_base_delay": 0.0, "cache_ttl": 3600}

DDG_HTML = (
    '<html><body>'
    '<a class="result__a" href="https://example.com/1">情绪<em>典当</em>行 知乎</a>'
    '<a class="result__a" href="https://example.com/2">某小说 页面</a>'
    '</body></html>'
)
BING_HTML = '<html><body><h2><a href="https://b.com/1">标题甲</a></h2></body></html>'
BAIDU_HTML = '<html><body><h3 class="t"><a href="https://u.com/1">标题乙</a></h3></body></html>'
FANQIE_JSON = '{"data": {"book_list": [{"title": "情绪典当行", "book_id": "7123456789"}]}}'


def _transport(handler):
    return httpx.MockTransport(handler)


class TestRetrievalClient(unittest.TestCase):
    def test_ddg_parse(self):
        client = RetrievalClient({**FAST, "backend": "ddg"},
                                 transport=_transport(lambda req: httpx.Response(200, text=DDG_HTML)))
        results = client.search("测试")
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].title, "情绪 典当 行 知乎")  # 标签已剥离
        self.assertEqual(results[0].url, "https://example.com/1")
        self.assertFalse(results[0].cached)

    def test_bing_and_baidu_parse(self):
        c1 = RetrievalClient({**FAST, "backend": "bing"},
                             transport=_transport(lambda req: httpx.Response(200, text=BING_HTML)))
        self.assertEqual(c1.search("q")[0].title, "标题甲")
        c2 = RetrievalClient({**FAST, "backend": "baidu"},
                             transport=_transport(lambda req: httpx.Response(200, text=BAIDU_HTML)))
        self.assertEqual(c2.search("q")[0].title, "标题乙")

    def test_fanqie_json_parse(self):
        client = RetrievalClient({**FAST, "backend": "fanqie_author"},
                                 transport=_transport(lambda req: httpx.Response(200, text=FANQIE_JSON)))
        results = client.search("情绪典当")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "情绪典当行")
        self.assertIn("7123456789", results[0].url)

    def test_cache_hit_avoids_second_request(self):
        calls = []

        def handler(request):
            calls.append(request.url)
            return httpx.Response(200, text=DDG_HTML)

        client = RetrievalClient({**FAST, "backend": "ddg"}, transport=_transport(handler))
        first = client.search("同词")
        second = client.search("同词")
        self.assertEqual(len(calls), 1)          # 第二次走缓存
        self.assertTrue(all(not r.cached for r in first))
        self.assertTrue(all(r.cached for r in second))
        self.assertEqual([r.title for r in first], [r.title for r in second])

    def test_cache_expiry(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(200, text=DDG_HTML)

        client = RetrievalClient({**FAST, "backend": "ddg", "cache_ttl": -1.0},
                                 transport=_transport(handler))
        client.search("x")
        client.search("x")
        self.assertEqual(len(calls), 2)          # TTL 为负 → 缓存永不命中

    def test_retry_then_success(self):
        attempts = []

        def handler(request):
            attempts.append(1)
            if len(attempts) < 3:
                return httpx.Response(503, text="busy")
            return httpx.Response(200, text=DDG_HTML)

        client = RetrievalClient({**FAST, "backend": "ddg"}, transport=_transport(handler))
        results = client.search("q")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(client.retry_count, 2)
        self.assertEqual(len(results), 2)

    def test_retry_exhausted_raises(self):
        client = RetrievalClient({**FAST, "backend": "ddg"},
                                 transport=_transport(lambda req: httpx.Response(500, text="x")))
        with self.assertRaises(RuntimeError):
            client.search("q")
        self.assertEqual(client.request_count, 3)   # 1 + 2 重试

    def test_transport_error_retried(self):
        attempts = []

        def handler(request):
            attempts.append(1)
            if len(attempts) < 2:
                raise httpx.ConnectError("reset", request=request)
            return httpx.Response(200, text=DDG_HTML)

        client = RetrievalClient({**FAST, "backend": "ddg"}, transport=_transport(handler))
        self.assertEqual(len(client.search("q")), 2)
        self.assertEqual(client.retry_count, 1)

    def test_unknown_backend_raises(self):
        client = RetrievalClient({**FAST, "backend": "ddg"})
        with self.assertRaises(ValueError):
            client.search("q", backend="google")

    def test_max_results_truncates(self):
        html = '<a class="result__a" href="https://e.com/%d">t%d</a>' * 20 % tuple(
            v for i in range(20) for v in (i, i))
        client = RetrievalClient({**FAST, "backend": "ddg", "max_results": 5},
                                 transport=_transport(lambda req: httpx.Response(200, text=html)))
        self.assertEqual(len(client.search("q")), 5)


if __name__ == "__main__":
    unittest.main()
