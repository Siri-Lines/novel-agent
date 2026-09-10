"""V2.1 重写闭环测试：触发规则 + 编辑循环（LLM 全部走 ScriptedLLM，不消耗 API）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.pipeline import Pipeline, PipelineRunner, Stage, need_rewrite
from database.db import init_db
from tests.fakes import BAD_REVIEW, GOOD_REVIEW, ScriptedLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_OK


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def setup_chapter(db):
    """直接构造处于 WRITING 阶段、已有初稿的 book + chapter。"""
    cur = db.execute(
        "INSERT INTO books (title, idea, story_bible, status) VALUES ('测试', '{}', ?, 'WRITING')",
        (json.dumps(BIBLE, ensure_ascii=False),),
    )
    book_id = cur.lastrowid
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, ?, 'DRAFT')",
        (book_id, json.dumps(CARD, ensure_ascii=False), "# 初稿正文"),
    )
    db.commit()
    return book_id, cur.lastrowid


CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "consistency": {"pass_score": 80},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500},
}


class TestNeedRewrite(unittest.TestCase):
    """触发规则：严重问题优先 + 综合评分辅助。"""

    def test_no_rewrite_when_healthy(self):
        self.assertFalse(need_rewrite(dict(GOOD_REVIEW)))

    def test_low_hook_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "hook_score": 60}))

    def test_low_commercial_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "commercial_score": 60}))

    def test_low_agency_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "protagonist_agency_score": 60}))

    def test_low_power_system_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "power_system_score": 60}))

    def test_low_pull_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "next_chapter_pull_score": 60}))

    def test_low_ai_flavor_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "ai_flavor_score": 50}))
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "ai_flavor_score": 55}))  # 边界不触发

    def test_info_overload_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "information_overload": True}))

    def test_abrupt_high_triggers_only(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "abrupt_terms_severity": "high"}))
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "abrupt_terms_severity": "low"}))

    def test_core_flaw_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "core_flaw": "主角全程被动"}))

    def test_overall_below_75_follows_editor(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "overall_score": 70, "rewrite_recommended": True}))
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "overall_score": 70, "rewrite_recommended": False}))

    def test_overall_75_boundary_keeps(self):
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "overall_score": 75}))

    def test_over_target_verdict_triggers(self):
        self.assertTrue(need_rewrite({**GOOD_REVIEW, "length_verdict": "OVER_TARGET"}))

    def test_over_target_acceptable_does_not_trigger(self):
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "length_verdict": "OVER_TARGET_BUT_ACCEPTABLE"}))

    def test_novelty_low_does_not_trigger_rewrite(self):
        # 重复风险不直接触发重写（由下一章大纲规避），即使风险为 high
        self.assertFalse(need_rewrite({**GOOD_REVIEW, "novelty_score": 20, "repetition_risk": "high"}))


class TestEditLoop(unittest.TestCase):
    """编辑闭环：初稿评审 → 定点重写 → 最佳版本选择。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_chapter(self.db)

    def tearDown(self):
        self.db.close()

    def _run(self, llm):
        return PipelineRunner(self.db, llm, CONFIG).edit_chapter(self.chapter_id)

    def _stage(self):
        return Pipeline(self.db).current_stage(self.book_id)

    def _content(self):
        return self.db.execute(
            "SELECT content FROM chapters WHERE id = ?", (self.chapter_id,)
        ).fetchone()["content"]

    def test_no_rewrite_needed(self):
        result = self._run(ScriptedLLM(json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW)]))
        self.assertEqual(result["rewrite_count"], 0)
        self.assertEqual(result["final_version"], "original")
        self.assertEqual(self._stage(), Stage.EDITING)
        self.assertEqual(self._content(), "# 初稿正文")

    def test_one_rewrite(self):
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 重写1"],
        )
        result = self._run(llm)
        self.assertEqual(result["rewrite_count"], 1)
        self.assertEqual(result["final_version"], "rewrite_1")
        self.assertEqual(self._content(), "# 重写1")

    def test_two_rewrites(self):
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), dict(BAD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 重写1", "# 重写2"],
        )
        result = self._run(llm)
        self.assertEqual(result["rewrite_count"], 2)
        self.assertEqual(result["final_version"], "rewrite_2")
        self.assertEqual(self._content(), "# 重写2")

    def test_max_rewrites_capped(self):
        # 三次评审都触发重写：最多重写 2 次，最后一次评审作为最终评审
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), dict(BAD_REVIEW), dict(BAD_REVIEW)],
            chat_responses=["# 重写1", "# 重写2"],
        )
        result = self._run(llm)
        self.assertEqual(result["rewrite_count"], 2)
        self.assertEqual(result["final_version"], "rewrite_2")
        self.assertEqual(result["final_review"]["hook_score"], 55)
        self.assertEqual(len(llm.chat_queue), 0)  # 第 3 次重写未被调用

    def test_worse_score_keeps_previous(self):
        worse = {**GOOD_REVIEW, "overall_score": 60}
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), worse],
            chat_responses=["# 重写1", "# 不应被调用的重写2"],
        )
        result = self._run(llm)
        self.assertEqual(result["rewrite_count"], 1)  # 重写发生过，但被否决
        self.assertEqual(result["final_version"], "original")
        self.assertEqual(self._content(), "# 初稿正文")
        self.assertEqual(len(llm.chat_queue), 1)  # 第二次重写未被调用

    def test_new_problems_keeps_previous(self):
        with_new_problems = {
            **GOOD_REVIEW, "should_accept": False,
            "new_problems_introduced": ["引入新设定"],
        }
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), with_new_problems],
            chat_responses=["# 重写1", "# 不应被调用的重写2"],
        )
        result = self._run(llm)
        self.assertEqual(result["final_version"], "original")
        self.assertEqual(self._content(), "# 初稿正文")
        self.assertEqual(len(llm.chat_queue), 1)

    def test_reviews_persisted_with_versions(self):
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 重写1"],
        )
        self._run(llm)
        rows = self.db.execute(
            "SELECT issues FROM reviews WHERE chapter_id = ? AND agent = 'editor' ORDER BY id",
            (self.chapter_id,),
        ).fetchall()
        versions = [json.loads(r["issues"]).get("version") for r in rows]
        self.assertEqual(versions, ["original", "rewrite_1"])


if __name__ == "__main__":
    unittest.main()
