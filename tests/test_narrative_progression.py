"""V2.3 P2 Narrative Progression：Editor 评审字段契约 / 落库 / Memory 传递 / need_rewrite 隔离。

单元测试只验证字段契约与行为隔离（LLM 替身，零 API 消耗）；
NP 的真实判定质量由真机 DeepSeek 验证。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.editor_agent import EditorAgent
from core.pipeline import PipelineRunner, need_rewrite
from database.db import init_db
from tests.fakes import GOOD_REVIEW, ScriptedLLM, StaticLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_OK, GATE_PASS

CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "consistency": {"pass_score": 80},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500},
}

NP_FIELDS = (
    "state_changes", "relationship_changes", "knowledge_changes",
    "irreversible_consequences", "narrative_progression_score",
    "story_state_advanced", "story_state_advance_reason",
    "chapter_function", "power_dependency",
)

NP_REVIEW = {
    **GOOD_REVIEW,
    "state_changes": ["林默从被调查者变为典当行合伙人"],
    "relationship_changes": ["林默与赵九：交易关系 → 相互利用"],
    "knowledge_changes": {
        "protagonist": ["典当行背后有更大组织"],
        "reader": ["赵九的妹妹曾被典当"],
        "other_characters": [],
    },
    "irreversible_consequences": ["赵九知道了林默的能力来源"],
    "narrative_progression_score": 85,
    "story_state_advanced": True,
    "story_state_advance_reason": "主角身份与关键关系发生实质变化",
    "chapter_function": {"primary": "negotiation", "secondary": "discovery"},
    "power_dependency": "low",
}

MEMORY_WITH_NP = {
    "chapter_number": 1,
    "what_happened": ["林默典当焦虑获得护盾"],
    "narrative_progression": {
        "chapter_function": {"primary": "discovery", "secondary": ""},
        "state_changes": ["林默从普通人变为拥有典当能力的人"],
        "relationship_changes": ["林默与典当行：陌生 → 交易关系"],
        "knowledge_changes": {
            "protagonist": ["情绪可以典当"],
            "reader": ["典当行规则"],
            "other_characters": [],
        },
        "irreversible_consequences": ["林默失去了焦虑情绪"],
    },
}

CONSISTENCY_OK = {"score": 90, "hard_conflicts": [], "warnings": [], "suggestions": []}
NOVELTY_OK = {"novelty_score": 85, "repetition_risk": "low",
              "chapter_engine": {"engine_type": "discovery"}}


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def setup_book(db, status="WRITING"):
    cur = db.execute(
        "INSERT INTO books (title, idea, story_bible, status) VALUES ('测试', '{}', ?, ?)",
        (json.dumps(BIBLE, ensure_ascii=False), status),
    )
    book_id = cur.lastrowid
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, '# 第一章正文', 'DRAFT')",
        (book_id, json.dumps(CARD, ensure_ascii=False)),
    )
    db.commit()
    return book_id, cur.lastrowid


class TestEditorNarrativeProgression(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_book(self.db)

    def tearDown(self):
        self.db.close()

    def test_run_setdefaults_missing_fields(self):
        editor = EditorAgent(StaticLLM(), self.db, CONFIG)
        review = editor.run(self.chapter_id)
        self.assertEqual(review["state_changes"], [])
        self.assertEqual(review["relationship_changes"], [])
        self.assertEqual(review["knowledge_changes"],
                         {"protagonist": [], "reader": [], "other_characters": []})
        self.assertEqual(review["irreversible_consequences"], [])
        self.assertEqual(review["narrative_progression_score"], 0)
        self.assertFalse(review["story_state_advanced"])
        self.assertEqual(review["story_state_advance_reason"], "LLM 未输出该字段")
        self.assertEqual(review["chapter_function"], {"primary": "", "secondary": ""})
        self.assertEqual(review["power_dependency"], "none")

    def test_run_preserves_np_fields_and_persists(self):
        editor = EditorAgent(StaticLLM(dict(NP_REVIEW)), self.db, CONFIG)
        review = editor.run(self.chapter_id)
        self.assertEqual(review["narrative_progression_score"], 85)
        self.assertTrue(review["story_state_advanced"])
        self.assertEqual(review["chapter_function"]["primary"], "negotiation")
        row = self.db.execute(
            "SELECT issues FROM reviews WHERE chapter_id = ? AND agent = 'editor'",
            (self.chapter_id,),
        ).fetchone()
        stored = json.loads(row["issues"])
        for k in NP_FIELDS:
            self.assertIn(k, stored)
        self.assertEqual(stored["knowledge_changes"]["reader"], ["赵九的妹妹曾被典当"])

    def test_run_with_compare_review_gets_np_defaults(self):
        editor = EditorAgent(StaticLLM(), self.db, CONFIG)
        review = editor.run(self.chapter_id, compare_with={"overall_score": 70})
        self.assertIn("rewrite_effective", review)
        for k in NP_FIELDS:
            self.assertIn(k, review)


class TestMemoryNarrativeProgression(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_book(self.db)

    def tearDown(self):
        self.db.close()

    def test_remember_setdefaults_narrative_progression(self):
        llm = ScriptedLLM(json_responses=[{"chapter_number": 1, "what_happened": ["x"]}])
        EditorAgent(llm, self.db, CONFIG).remember(self.chapter_id)
        row = self.db.execute(
            "SELECT issues FROM reviews WHERE chapter_id = ? AND agent = 'memory'",
            (self.chapter_id,),
        ).fetchone()
        np_ = json.loads(row["issues"])["narrative_progression"]
        self.assertEqual(np_["chapter_function"], {"primary": "", "secondary": ""})
        self.assertEqual(np_["state_changes"], [])
        self.assertEqual(np_["relationship_changes"], [])
        self.assertEqual(np_["knowledge_changes"],
                         {"protagonist": [], "reader": [], "other_characters": []})
        self.assertEqual(np_["irreversible_consequences"], [])

    def test_memory_context_exposes_narrative_progression_to_next_chapter(self):
        llm = ScriptedLLM(json_responses=[dict(MEMORY_WITH_NP)])
        EditorAgent(llm, self.db, CONFIG).remember(self.chapter_id)
        ctx = EditorAgent(StaticLLM(), self.db, CONFIG).memory_context(self.book_id, 99)
        self.assertIn("narrative_progression", ctx)
        self.assertIn("情绪可以典当", ctx)


class TestNeedRewriteIsolation(unittest.TestCase):
    """NP 字段是诊断数据：不触发、也不阻止既有重写规则。"""

    def review(self, **overrides):
        rv = dict(GOOD_REVIEW)
        rv.update(overrides)
        return rv

    def test_np_low_does_not_trigger_rewrite(self):
        rv = self.review(narrative_progression_score=10, story_state_advanced=False,
                         story_state_advance_reason="无有效增量")
        self.assertFalse(need_rewrite(rv))

    def test_np_high_does_not_block_threshold_rewrite(self):
        rv = self.review(hook_score=55, narrative_progression_score=90,
                         story_state_advanced=True)
        self.assertTrue(need_rewrite(rv))

    def test_power15_none_np_high_still_rewrites_under_existing_threshold(self):
        # REWRITE_SCORE_THRESHOLDS 保持不变：power_system_score=15 < 65 仍触发重写。
        # power_dependency 仅作诊断数据，本阶段不软化阈值（见最终报告中的已知矛盾）。
        rv = self.review(power_system_score=15, power_dependency="none",
                         narrative_progression_score=85, story_state_advanced=True)
        self.assertTrue(need_rewrite(rv))

    def test_overall_below_75_follows_rewrite_recommended_not_np(self):
        rv = self.review(overall_score=72, rewrite_recommended=False,
                         narrative_progression_score=5, story_state_advanced=False)
        self.assertFalse(need_rewrite(rv))
        rv["rewrite_recommended"] = True
        rv["narrative_progression_score"] = 95
        self.assertTrue(need_rewrite(rv))


class TestFlowCompatibility(unittest.TestCase):
    """memory 含 narrative_progression 时，连续生产与 Card Gate 等既有流程不受影响。"""

    def setUp(self):
        self.db, self.tmp = make_db()

    def tearDown(self):
        self.db.close()

    def test_produce_next_chapter_with_np_memory(self):
        book_id, _ = setup_book(self.db, status="CONSISTENCY_CHECK")
        llm = ScriptedLLM(
            json_responses=[{**CARD, "elapsed_days": 0.1}, dict(GATE_PASS), dict(COMPLIANCE_OK), dict(NP_REVIEW),
                            dict(CONSISTENCY_OK), dict(MEMORY_WITH_NP), dict(NOVELTY_OK)],
            chat_responses=["# 第二章正文"],
        )
        runner = PipelineRunner(self.db, llm, CONFIG)
        result = runner.produce_next_chapter(book_id, 2)
        self.assertEqual(result["chapter_no"], 2)
        self.assertTrue(result["card_gate"]["passed"])
        self.assertEqual(
            result["edit"]["final_review"]["narrative_progression_score"], 85)
        agents = {r["agent"] for r in self.db.execute(
            "SELECT agent FROM reviews WHERE chapter_id = ?", (result["chapter_id"],)
        ).fetchall()}
        self.assertEqual(agents, {"editor", "consistency", "memory", "novelty",
                                  "card_gate", "card_compliance"})


if __name__ == "__main__":
    unittest.main()
