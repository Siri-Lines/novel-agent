"""Pipeline 状态机与端到端流程测试（LLM 走 tests.fakes 替身，不消耗 API）。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.pipeline import Pipeline, PipelineRunner, Stage
from database.db import init_db
from tests.fakes import KeywordLLM
from tests.fixtures import BIBLE, CARD, CONFIRMATION_CONFIRM, GATE_PASS


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def insert_book(db, status="IDEA"):
    cur = db.execute("INSERT INTO books (title, status) VALUES (?, ?)", ("测试", status))
    db.commit()
    return cur.lastrowid


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()

    def tearDown(self):
        self.db.close()

    def test_advance_full_chain(self):
        book_id = insert_book(self.db)
        p = Pipeline(self.db)
        seen = [p.current_stage(book_id)]
        for _ in range(len(Stage) - 1):
            p.advance(book_id)
            seen.append(p.current_stage(book_id))
        self.assertEqual(seen, list(Stage))

    def test_advance_terminal_raises(self):
        book_id = insert_book(self.db, status="EXPORTED")
        with self.assertRaises(ValueError):
            Pipeline(self.db).advance(book_id)

    def test_fallback(self):
        book_id = insert_book(self.db, status="EDITING")
        self.assertEqual(Pipeline(self.db).fallback(book_id), Stage.WRITING)

    def test_fallback_disabled_raises(self):
        book_id = insert_book(self.db, status="EDITING")
        with self.assertRaises(RuntimeError):
            Pipeline(self.db, allow_fallback=False).fallback(book_id)

    def test_current_stage_missing_book_raises(self):
        with self.assertRaises(ValueError):
            Pipeline(self.db).current_stage(999)


class TestRunnerFlow(unittest.TestCase):
    """端到端跑通单章生产链（全部 LLM 调用走 FakeLLM）。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.config = {
            "output": {"novels_dir": str(Path(self.tmp) / "out")},
            "pipeline": {"allow_fallback": True},
            "consistency": {"pass_score": 80},
            "writing": {"target_words": 100},
        }
        self.llm = KeywordLLM(json_responses={
            "市场情况": {"heat": 8, "audience": "读者", "trends": [],
                         "differentiation": [], "risks": []},
            "候选选题": {"ideas": [{"title": "觉醒者", "hook": "简介", "genre": "都市",
                                    "selling_points": ["爽"]}]},
            "完整 Story Bible": BIBLE,
            "生成 Chapter Card": CARD,
            "Card Gate": GATE_PASS,
            "审阅以下章节": {"hook_score": 80, "commercial_score": 80, "power_system_score": 80,
                             "information_density_score": 80, "ai_flavor_score": 82,
                             "protagonist_agency_score": 80, "next_chapter_pull_score": 80,
                             "overall_score": 82, "information_overload": False,
                             "overloaded_elements": [], "overload_suggestion": "",
                             "abrupt_mystery_terms": [], "abrupt_terms_severity": "none",
                             "core_event": "张三首次具现武器", "next_chapter_pull": "妹妹为什么知道",
                             "length_verdict": "NORMAL", "problems": [], "revision_suggestions": []},
            "一致性审查员": {"score": 90, "hard_conflicts": [], "warnings": [], "suggestions": []},
        })
        self.runner = PipelineRunner(self.db, self.llm, self.config)

    def tearDown(self):
        self.db.close()

    def test_full_chain_to_export(self):
        book_id = self.runner.create_book(title="觉醒者", genre="都市", topic="都市异能")
        self.assertEqual(self.runner.pipeline.current_stage(book_id), Stage.IDEA)

        self.runner.analyze_market(book_id)
        ideas = self.runner.generate_ideas(book_id, count=1)
        self.assertEqual(len(ideas), 1)
        idea = self.runner.select_idea(book_id, 0)
        self.assertEqual(idea["title"], "觉醒者")
        self.assertEqual(self.runner.pipeline.current_stage(book_id), Stage.SELECTED)

        bible = self.runner.build_story_bible(book_id)
        self.assertEqual(len(bible["characters"]), 1)

        chapter_id, card = self.runner.generate_chapter_card(book_id, 1)
        self.assertEqual(card["title"], "觉醒")

        content = self.runner.write_chapter(chapter_id)
        self.assertIn("测试正文", content)

        review = self.runner.review_chapter(chapter_id)
        self.assertEqual(review["overall_score"], 82)

        result = self.runner.check_consistency(chapter_id)
        self.assertTrue(result["passed"])

        self.runner.approve(book_id)
        out = self.runner.export_book(book_id)
        self.assertTrue(out.exists())
        self.assertIn("# 觉醒者", out.read_text(encoding="utf-8"))
        self.assertEqual(self.runner.pipeline.current_stage(book_id), Stage.EXPORTED)

        # 数据持久化检查
        n_char = self.db.execute(
            "SELECT COUNT(*) AS c FROM characters WHERE book_id = ?", (book_id,)
        ).fetchone()["c"]
        self.assertGreaterEqual(n_char, 1)
        review_agents = {r["agent"] for r in self.db.execute(
            "SELECT agent FROM reviews WHERE chapter_id = ?", (chapter_id,)
        ).fetchall()}
        self.assertEqual(review_agents, {"editor", "consistency", "card_gate"})

    def test_consistency_fail_triggers_fallback(self):
        llm = KeywordLLM(json_responses={
            "候选选题": {"ideas": [{"title": "觉醒者", "hook": "简介"}]},
            "完整 Story Bible": BIBLE,
            "生成 Chapter Card": CARD,
            "Card Gate": GATE_PASS,
            "审阅以下章节": {"overall_score": 70, "problems": [], "revision_suggestions": []},

            "一致性审查员": {"score": 50, "hard_conflicts": [{"type": "人物", "description": "冲突",
                                                             "suggestion": "改"}],
                             "warnings": [], "suggestions": []},
            "硬冲突二次确认": dict(CONFIRMATION_CONFIRM),
        }, text_response="# 正文")
        runner = PipelineRunner(self.db, llm, self.config)
        book_id = runner.create_book(title="x", topic="y")
        runner.generate_ideas(book_id)
        runner.select_idea(book_id)
        runner.build_story_bible(book_id)
        chapter_id, _ = runner.generate_chapter_card(book_id, 1)
        runner.write_chapter(chapter_id)
        runner.review_chapter(chapter_id)
        result = runner.check_consistency(chapter_id)
        self.assertFalse(result["passed"])
        self.assertEqual(runner.pipeline.current_stage(book_id), Stage.EDITING)

    def test_wrong_order_raises(self):
        book_id = self.runner.create_book(title="x", topic="y")
        with self.assertRaises(RuntimeError):
            self.runner.build_story_bible(book_id)  # 还在 IDEA，不能直接建 Bible

    def test_select_idea_before_generate_raises(self):
        book_id = self.runner.create_book(title="x", topic="y")
        with self.assertRaises(RuntimeError):
            self.runner.select_idea(book_id)


if __name__ == "__main__":
    unittest.main()
