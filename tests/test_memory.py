"""V2.2 Chapter Memory 与多章连续生产测试（LLM 走 ScriptedLLM，不消耗 API）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.editor_agent import EditorAgent
from core.pipeline import Pipeline, PipelineRunner, Stage
from database.db import init_db
from tests.fakes import GOOD_REVIEW, ScriptedLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_OK, CONFIRMATION_CONFIRM, GATE_PASS

MEMORY = {
    "chapter_number": 99,  # 故意写错，代码应强制以数据库为准
    "what_happened": ["林默典当焦虑获得护盾"],
    "character_states": [
        {"name": "林默", "emotion_state": "平静但异常", "goal": "弄清典当行真相",
         "knowledge": ["情绪可典当"], "unknowns": ["叔公之死"], "relationships": [],
         "mental_change": "失去焦虑后对悲剧新闻无感"},
    ],
    "ability_state": {
        "emotions_owned": [], "emotions_lost": ["焦虑"],
        "emotion_partners": [{"name": "小焦", "state": "活跃"}],
        "abilities": ["焦虑护盾"], "limitations": ["护盾持续时间短"],
        "mental_state": "情感开始缺失", "costs_paid": ["失去焦虑情绪"],
    },
    "worldbuilding_added": ["典当行规则"],
    "foreshadowing_added": ["叔公短信"], "foreshadowing_paid": [],
    "unresolved_questions": ["叔公为何选中林默"],
    "next_chapter_constraints": ["林默不能再感到焦虑"],
    "do_not_repeat": ["深夜办公室", "焦虑护盾"],
}

NOVELTY = {
    "novelty_score": 85, "repeated_elements": [], "repeated_patterns": [],
    "new_elements": ["新地点"], "advances_story": True, "suggestions": [],
}

CONSISTENCY_OK = {"score": 90, "hard_conflicts": [], "warnings": [], "suggestions": []}
CONSISTENCY_FAIL = {"score": 50, "hard_conflicts": [{"type": "人物", "description": "状态回退", "suggestion": "改"}],
                    "warnings": [], "suggestions": []}

CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "consistency": {"pass_score": 80},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500},
}


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def setup_book(db, status="CONSISTENCY_CHECK"):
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


class TestChapterMemory(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_book(self.db)

    def tearDown(self):
        self.db.close()

    def _editor(self, llm):
        return EditorAgent(llm, self.db, CONFIG)

    def _memory_rows(self):
        return self.db.execute(
            "SELECT issues FROM reviews WHERE book_id = ? AND agent = 'memory'",
            (self.book_id,),
        ).fetchall()

    def test_remember_persists_memory(self):
        editor = self._editor(ScriptedLLM(json_responses=[dict(MEMORY)]))
        mem = editor.remember(self.chapter_id)
        self.assertEqual(mem["chapter_number"], 1)  # 代码强制，无视 LLM 的 99
        rows = self._memory_rows()
        self.assertEqual(len(rows), 1)
        stored = json.loads(rows[0]["issues"])
        self.assertEqual(stored["ability_state"]["emotions_lost"], ["焦虑"])
        self.assertEqual(stored["do_not_repeat"], ["深夜办公室", "焦虑护盾"])

    def test_remember_setdefaults_new_fields(self):
        # LLM 漏掉新字段时，代码兜底保证结构完整
        editor = self._editor(ScriptedLLM(json_responses=[dict(MEMORY)]))
        editor.remember(self.chapter_id)
        stored = json.loads(self._memory_rows()[0]["issues"])
        ab = stored["ability_state"]
        for k in ("current_abilities", "locked_abilities", "ability_limits", "next_unlock_conditions"):
            self.assertIn(k, ab)
        rep = stored["repetition_memory"]
        for k in ("recurring_elements", "recent_story_patterns",
                  "repeated_elements_with_new_meaning", "overused_patterns"):
            self.assertIn(k, rep)
        self.assertIn("foreshadowing_execution", stored)

    def test_memory_context_aggregates_in_order(self):
        editor = self._editor(ScriptedLLM(json_responses=[dict(MEMORY)]))
        editor.remember(self.chapter_id)
        ctx = editor.memory_context(self.book_id, 99)
        self.assertIn("焦虑", ctx)
        self.assertEqual(editor.memory_context(self.book_id, 1), "（无前文记忆）")

    def test_novelty_persists(self):
        editor = self._editor(ScriptedLLM(json_responses=[dict(NOVELTY)]))
        result = editor.check_novelty(self.chapter_id)
        self.assertEqual(result["novelty_score"], 85)
        row = self.db.execute(
            "SELECT score, summary FROM reviews WHERE chapter_id = ? AND agent = 'novelty'",
            (self.chapter_id,),
        ).fetchone()
        self.assertEqual(row["score"], 85)
        self.assertIn("85", row["summary"])

    def test_novelty_setdefaults_new_fields(self):
        editor = self._editor(ScriptedLLM(json_responses=[{"novelty_score": 70}]))
        result = editor.check_novelty(self.chapter_id)
        for k in ("recurring_elements", "acceptable_repetition", "overused_patterns",
                  "new_story_value"):
            self.assertIn(k, result)
        self.assertEqual(result["repetition_risk"], "low")
        engine = result["chapter_engine"]
        for k in ("engine_type", "beats", "structural_similarity_to_recent",
                  "repeated_resolution_method", "risk"):
            self.assertIn(k, engine)


class TestMultiChapter(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()

    def tearDown(self):
        self.db.close()

    def _runner(self, llm):
        return PipelineRunner(self.db, llm, CONFIG)

    def _produce(self, llm):
        book_id, chapter_id = setup_book(self.db)
        runner = self._runner(llm)
        result = runner.produce_next_chapter(book_id, 2)
        return book_id, chapter_id, runner, result

    def test_produce_next_chapter_full_flow(self):
        llm = ScriptedLLM(
            json_responses=[{**CARD, "elapsed_days": 0.1}, dict(GATE_PASS), dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(CONSISTENCY_OK), dict(MEMORY), dict(NOVELTY)],
            chat_responses=["# 第二章正文"],
        )
        book_id, _, runner, result = self._produce(llm)
        self.assertEqual(result["chapter_no"], 2)
        self.assertEqual(result["consistency"]["passed"], True)
        self.assertEqual(result["novelty"]["novelty_score"], 85)
        self.assertTrue(result["card_gate"]["passed"])
        self.assertTrue(result["edit"]["compliance"]["card_compliance"]["passed"])
        self.assertEqual(result["card_gate_attempts"], 1)
        self.assertEqual(runner.pipeline.current_stage(book_id), Stage.CONSISTENCY_CHECK)
        # 第二章全部产物落库
        ch2 = self.db.execute(
            "SELECT content FROM chapters WHERE book_id = ? AND chapter_no = 2", (book_id,)
        ).fetchone()
        self.assertEqual(ch2["content"], "# 第二章正文")
        agents = {r["agent"] for r in self.db.execute(
            "SELECT agent FROM reviews WHERE chapter_id = ?", (result["chapter_id"],)
        ).fetchall()}
        self.assertEqual(agents, {"editor", "consistency", "memory", "novelty",
                                  "card_gate", "card_compliance"})

    def test_produce_next_chapter_consistency_fail(self):
        llm = ScriptedLLM(
            json_responses=[{**CARD, "elapsed_days": 0.1}, dict(GATE_PASS), dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(CONSISTENCY_FAIL), dict(CONFIRMATION_CONFIRM),
                            dict(MEMORY), dict(NOVELTY)],
            chat_responses=["# 第二章正文"],
        )
        book_id, _, runner, result = self._produce(llm)
        self.assertFalse(result["consistency"]["passed"])
        self.assertEqual(runner.pipeline.current_stage(book_id), Stage.EDITING)  # 已回退

    def test_wrong_stage_raises(self):
        book_id, _ = setup_book(self.db, status="IDEA")
        with self.assertRaises(RuntimeError):
            self._runner(ScriptedLLM()).produce_next_chapter(book_id, 2)

    def test_existing_chapter_raises(self):
        book_id, _ = setup_book(self.db)
        llm = ScriptedLLM(
            json_responses=[{**CARD, "elapsed_days": 0.1}, dict(GATE_PASS), dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(CONSISTENCY_OK), dict(MEMORY), dict(NOVELTY)],
            chat_responses=["# 第二章正文"],
        )
        self._runner(llm).produce_next_chapter(book_id, 2)
        with self.assertRaises(ValueError):
            self._runner(ScriptedLLM()).produce_next_chapter(book_id, 2)

    def test_backfill_chapter_memory(self):
        book_id, chapter_id = setup_book(self.db)
        runner = self._runner(ScriptedLLM(
            json_responses=[dict(MEMORY), dict(NOVELTY)],
        ))
        backfilled = runner.backfill_chapter_memory(book_id)
        self.assertEqual(backfilled, [1])
        agents = {r["agent"] for r in self.db.execute(
            "SELECT agent FROM reviews WHERE chapter_id = ?", (chapter_id,)
        ).fetchall()}
        self.assertEqual(agents, {"memory", "novelty"})
        # 幂等：第二次 backfill 不再补
        self.assertEqual(runner.backfill_chapter_memory(book_id), [])


if __name__ == "__main__":
    unittest.main()
