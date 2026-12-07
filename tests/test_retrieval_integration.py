"""V2.8 P1a 检索接入测试（零真实网络、零真实 API）。

覆盖：选题书名查重判定（title_check 纯代码启发式）/ MarketAgent 检索注入与降级 /
PipelineRunner.verify_ideas 选题两层分离。
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.pipeline import PipelineRunner, Stage
from core.retrieval import SearchResult
from core.title_check import check_title, classify_match, normalize_title
from database.db import init_db
from tests.fakes import KeywordLLM


class FakeRetriever:
    """RetrievalClient 替身：可预置结果或固定抛错。"""

    def __init__(self, results=None, error=None):
        self.results = results or []
        self.error = error
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        if self.error:
            raise RuntimeError(self.error)
        return list(self.results)


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


class TestClassifyMatch(unittest.TestCase):
    def test_exact_containment(self):
        # 《长生剑匣》 vs 《长生剑匣之剑道》——候选被结果包含
        self.assertEqual(classify_match("长生剑匣", "长生剑匣之剑道")[0], "exact")
        # 反向包含：结果标题是候选的子串
        self.assertEqual(classify_match("规则怪谈：死者的笔迹", "死者的笔迹")[0], "exact")

    def test_near_common_substring(self):
        # 《灰烬男爵》 vs 《灰烬领主》——共享"灰烬"
        match_type, frag = classify_match("灰烬男爵", "灰烬领主")
        self.assertEqual(match_type, "near")
        self.assertEqual(frag, "灰烬")

    def test_generic_word_is_not_collision(self):
        # 只共享"小说"等通用词 → 无信号
        self.assertEqual(classify_match("深渊行者", "某作者的小说")[0], "none")

    def test_no_overlap(self):
        self.assertEqual(classify_match("池聿", "番茄小说排行榜")[0], "none")

    def test_punctuation_normalized(self):
        self.assertEqual(normalize_title("《规则怪谈：死者的笔迹》"),
                         normalize_title("规则怪谈 死者的笔迹"))
        self.assertEqual(classify_match("规则怪谈：死者的笔迹", "规则怪谈死者的笔迹")[0], "exact")


class TestCheckTitle(unittest.TestCase):
    def test_high_risk_with_exact_match(self):
        retriever = FakeRetriever(results=[
            SearchResult("长生剑匣之剑道 最新章节", "https://qidian.com/1"),
            SearchResult("无关结果", "https://example.com/2"),
        ])
        check = check_title(retriever, "长生剑匣")
        self.assertEqual(check["risk"], "high")
        self.assertEqual(check["match_type"], "exact")
        self.assertEqual(len(check["exact_matches"]), 1)
        self.assertEqual(len(check["results"]), 2)

    def test_medium_risk_near_match(self):
        retriever = FakeRetriever(results=[
            SearchResult("灰烬领主 番茄免费阅读", "https://fanqie.com/1"),
        ])
        check = check_title(retriever, "灰烬男爵")
        self.assertEqual(check["risk"], "medium")
        self.assertEqual(check["near_matches"][0]["common"], "灰烬")

    def test_low_risk(self):
        retriever = FakeRetriever(results=[SearchResult("完全无关", "https://x.com/1")])
        check = check_title(retriever, "池聿")
        self.assertEqual(check["risk"], "low")
        self.assertIn("不等于安全", check["note"])

    def test_retrieval_error_returns_unknown(self):
        retriever = FakeRetriever(error="connection refused")
        check = check_title(retriever, "任何书名")
        self.assertEqual(check["risk"], "unknown")
        self.assertIn("检索失败", check["error"])

    def test_empty_title(self):
        check = check_title(FakeRetriever(), "")
        self.assertEqual(check["risk"], "unknown")


class TestMarketRetrieval(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.llm = KeywordLLM(json_responses={
            "市场情况": {"heat": 8, "audience": "读者", "trends": [],
                         "differentiation": [], "risks": []},
        })
        from agents.market_agent import MarketAgent
        self.agent = MarketAgent(self.llm, self.db, {})
        cur = self.db.execute(
            "INSERT INTO books (title, status, idea) VALUES (?, 'IDEA', ?)",
            ("书", '{"topic": "规则怪谈"}'),
        )
        self.db.commit()
        self.book_id = cur.lastrowid

    def tearDown(self):
        self.db.close()

    def test_search_results_injected_into_prompt(self):
        self.agent.retrieval = FakeRetriever(results=[
            SearchResult("规则怪谈 题材分析", "https://example.com/1"),
        ])
        analysis = self.agent.run(self.book_id)
        prompt = self.llm.last_prompt
        self.assertIn("https://example.com/1", prompt)
        self.assertIn("规则怪谈", prompt)
        self.assertEqual(analysis["retrieval_status"], "ok")
        self.assertEqual(analysis["sources"], [])
        self.assertEqual(analysis["competitors"], [])
        self.assertEqual(analysis["retrieval_queries"],
                         ["规则怪谈 网文", "规则怪谈 番茄小说"])

    def test_disabled_retrieval_degrades(self):
        self.agent.retrieval = None
        analysis = self.agent.run(self.book_id)
        self.assertEqual(analysis["retrieval_status"], "disabled")
        self.assertIn("检索未启用", self.llm.last_prompt)
        self.assertIn("C 级", self.llm.last_prompt)

    def test_retrieval_error_degrades_not_raises(self):
        self.agent.retrieval = FakeRetriever(error="boom")
        analysis = self.agent.run(self.book_id)
        self.assertEqual(analysis["retrieval_status"], "error")
        self.assertIn("禁止编造", self.llm.last_prompt)

    def test_partial_failure_counts_other_queries(self):
        class HalfBroken:
            def __init__(self):
                self.n = 0

            def search(self, query):
                self.n += 1
                if self.n == 1:
                    raise RuntimeError("first fails")
                return [SearchResult("结果", "https://ok.com/1")]

        self.agent.retrieval = HalfBroken()
        analysis = self.agent.run(self.book_id)
        self.assertEqual(analysis["retrieval_status"], "partial")
        self.assertIn("https://ok.com/1", self.llm.last_prompt)


class TestVerifyIdeas(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.config = {"pipeline": {"allow_fallback": True}}
        self.llm = KeywordLLM(json_responses={
            "候选选题": {"ideas": [
                {"title": "长生剑匣", "hook": "h", "genre": "修仙"},
                {"title": "干净书名", "hook": "h", "genre": "都市"},
            ]},
        })
        self.runner = PipelineRunner(self.db, self.llm, self.config)

    def tearDown(self):
        self.db.close()

    def _make_book(self):
        book_id = self.runner.create_book(title="x", topic="y")
        self.runner.generate_ideas(book_id, count=2)
        return book_id

    def test_verify_writes_title_check(self):
        book_id = self._make_book()
        self.runner.retrieval = FakeRetriever(results=[
            SearchResult("长生剑匣之剑道", "https://qidian.com/1"),
            SearchResult("不相关", "https://example.com/2"),
        ])
        ideas = self.runner.verify_ideas(book_id)
        self.assertEqual(ideas[0]["title_check"]["risk"], "high")
        self.assertEqual(ideas[1]["title_check"]["risk"], "low")
        # 持久化检查
        import json as _json
        row = self.db.execute("SELECT idea FROM books WHERE id = ?", (book_id,)).fetchone()
        stored = _json.loads(row["idea"])["ideas"]
        self.assertEqual(stored[0]["title_check"]["match_type"], "exact")
        self.assertEqual(stored[1]["title_check"]["risk"], "low")

    def test_select_idea_preserves_title_check(self):
        book_id = self._make_book()
        self.runner.retrieval = FakeRetriever(results=[
            SearchResult("长生剑匣之剑道", "https://qidian.com/1"),
        ])
        self.runner.verify_ideas(book_id)
        idea = self.runner.select_idea(book_id, index=1)  # 选干净的那个
        self.assertEqual(idea["title_check"]["risk"], "low")
        self.assertEqual(self.runner.pipeline.current_stage(book_id), Stage.SELECTED)

    def test_disabled_retrieval_marks_unknown(self):
        book_id = self._make_book()  # 无 retrieval 配置 → runner.retrieval 为 None
        ideas = self.runner.verify_ideas(book_id)
        for idea in ideas:
            self.assertEqual(idea["title_check"]["risk"], "unknown")
            self.assertIn("检索未启用", idea["title_check"]["error"])

    def test_verify_requires_generated_ideas(self):
        book_id = self.runner.create_book(title="x", topic="y")
        with self.assertRaises(RuntimeError):
            self.runner.verify_ideas(book_id)

    def test_runner_builds_retrieval_from_config(self):
        runner = PipelineRunner(self.db, self.llm, {
            "retrieval": {"enabled": True, "retry_base_delay": 0.0},
        })
        self.assertIsNotNone(runner.retrieval)
        self.assertIsNotNone(runner.agents["market"].retrieval)
        # 未启用时不构建
        runner2 = PipelineRunner(self.db, self.llm, {
            "retrieval": {"enabled": False},
        })
        self.assertIsNone(runner2.retrieval)
        self.assertIsNone(runner2.agents["market"].retrieval)


if __name__ == "__main__":
    unittest.main()
