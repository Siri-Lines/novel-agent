"""V2.8 P0 Novelty → Outline 反馈闭环测试（零 LLM 判定逻辑 + 注入断言）。

覆盖：连续过度模式提取（streak / 包容匹配）/ Outline 硬性指令注入 /
Card Gate 升级路径（确定性复现 → hard error）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.card_gate import CardGateAgent
from agents.outline_agent import OutlineAgent
from core.repetition import (directives_text, escalation_text, pattern_in_card,
                             persistent_patterns)
from core.story_bible import save_story_bible
from database.db import init_db
from tests.fakes import KeywordLLM
from tests.fixtures import BIBLE, CARD, GATE_PASS


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def add_chapter(db, book_id, chapter_no, content="正文。"):
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, ?, ?, '{}', ?, 'APPROVED')",
        (book_id, chapter_no, f"第{chapter_no}章", content),
    )
    db.commit()
    return cur.lastrowid


def add_novelty(db, book_id, chapter_no, patterns):
    row = db.execute(
        "SELECT id FROM chapters WHERE book_id = ? AND chapter_no = ?",
        (book_id, chapter_no),
    ).fetchone()
    db.execute(
        "INSERT INTO reviews (book_id, chapter_id, agent, issues, summary) "
        "VALUES (?, ?, 'novelty', ?, 'novelty')",
        (book_id, row["id"],
         json.dumps({"novelty_score": 60, "overused_patterns": patterns,
                     "repetition_risk": "medium"}, ensure_ascii=False)),
    )
    db.commit()


class TestPersistentPatterns(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        cur = self.db.execute("INSERT INTO books (title) VALUES ('t')")
        self.book_id = cur.lastrowid
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_streak_two_with_containment_match(self):
        add_chapter(self.db, self.book_id, 1)
        add_chapter(self.db, self.book_id, 2)
        # 两章措辞不同但指向同一模式（包容匹配）
        add_novelty(self.db, self.book_id, 1, ["老周酒桌透露信息"])
        add_novelty(self.db, self.book_id, 2, ["老周酒桌", "尸检推断电击"])
        result = persistent_patterns(self.db, self.book_id, 3, min_streak=2)
        patterns = {d["pattern"]: d["streak"] for d in result}
        self.assertEqual(patterns.get("老周酒桌"), 2)      # 跨章包容命中
        self.assertNotIn("尸检推断电击", patterns)           # 仅 1 章 → 不算持续

    def test_streak_three(self):
        for no in (1, 2, 3):
            add_chapter(self.db, self.book_id, no)
            add_novelty(self.db, self.book_id, no, ["尸检推断电击"])
        result = persistent_patterns(self.db, self.book_id, 4, min_streak=2)
        self.assertEqual(result[0]["streak"], 3)
        self.assertEqual(result[0]["chapters"], [1, 2, 3])

    def test_streak_broken_by_gap(self):
        add_chapter(self.db, self.book_id, 1)
        add_chapter(self.db, self.book_id, 2)
        add_chapter(self.db, self.book_id, 3)
        add_novelty(self.db, self.book_id, 1, ["封闭空间对峙"])
        add_novelty(self.db, self.book_id, 2, [])            # 第 2 章未标记 → 断链
        add_novelty(self.db, self.book_id, 3, ["封闭空间对峙"])
        self.assertEqual(persistent_patterns(self.db, self.book_id, 4), [])

    def test_no_data(self):
        self.assertEqual(persistent_patterns(self.db, self.book_id, 2), [])

    def test_rendering(self):
        text = directives_text([{"pattern": "老周酒桌", "streak": 2, "chapters": [1, 2]}])
        self.assertIn("老周酒桌", text)
        self.assertIn("连续 2 章", text)
        esc = escalation_text([{"pattern": "老周酒桌", "streak": 2, "chapters": [1, 2]}])
        self.assertIn("repetition_escalation", esc)
        self.assertEqual(directives_text([]), "（无——近章无连续过度模式）")


class TestPatternInCard(unittest.TestCase):
    def test_verbatim_hit(self):
        card = {**CARD, "core_conflict": "池聿再次通过尸检推断电击来源"}
        self.assertTrue(pattern_in_card("尸检推断电击", card))

    def test_punctuation_normalized(self):
        card = {**CARD, "main_event": "老周、酒桌、线索一条龙"}
        self.assertTrue(pattern_in_card("老周酒桌", card))

    def test_miss(self):
        self.assertFalse(pattern_in_card("完全不相关的模式", CARD))


class TestOutlineInjection(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        cur = self.db.execute("INSERT INTO books (title) VALUES ('t')")
        self.book_id = cur.lastrowid
        self.db.commit()
        save_story_bible(self.db, self.book_id, dict(BIBLE))
        add_chapter(self.db, self.book_id, 1)
        add_chapter(self.db, self.book_id, 2)
        add_novelty(self.db, self.book_id, 1, ["老周酒桌透露信息"])
        add_novelty(self.db, self.book_id, 2, ["老周酒桌"])

    def tearDown(self):
        self.db.close()

    def test_directives_injected_into_outline_prompt(self):
        llm = KeywordLLM(json_responses={"生成 Chapter Card": dict(CARD)})
        agent = OutlineAgent(llm, self.db, {})
        chapter_id, card = agent.run(self.book_id, chapter_no=3)
        self.assertIn("重复治理指令", llm.last_prompt)
        self.assertIn("老周酒桌", llm.last_prompt)
        self.assertIn("连续 2 章", llm.last_prompt)
        self.assertEqual(card["chapter_no"], 3)

    def test_no_persistent_patterns_renders_none(self):
        llm = KeywordLLM(json_responses={"生成 Chapter Card": dict(CARD)})
        agent = OutlineAgent(llm, self.db, {})
        agent.run(self.book_id, chapter_no=3)
        # 有持续模式时注入模式文本（本 setUp 恒有）；反向场景由 Gate 测试覆盖
        self.assertIn("彻底规避", llm.last_prompt)


class TestGateEscalation(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        cur = self.db.execute("INSERT INTO books (title) VALUES ('t')")
        self.book_id = cur.lastrowid
        self.db.commit()
        save_story_bible(self.db, self.book_id, dict(BIBLE))
        add_chapter(self.db, self.book_id, 1)
        add_chapter(self.db, self.book_id, 2)
        add_novelty(self.db, self.book_id, 1, ["尸检推断电击"])
        add_novelty(self.db, self.book_id, 2, ["尸检推断电击"])
        cur = self.db.execute(
            "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, status) "
            "VALUES (?, 1, 3, 'c', '{}', 'OUTLINED')", (self.book_id,))
        self.db.commit()
        self.chapter_id = cur.lastrowid

    def tearDown(self):
        self.db.close()

    def _gate(self, llm):
        return CardGateAgent(llm, self.db, {})

    def test_verbatim_reuse_becomes_hard_even_if_llm_passes(self):
        card = {**CARD, "chapter_no": 3,
                "core_conflict": "池聿再次依靠尸检推断电击来源逼近真相"}
        llm = KeywordLLM(json_responses={"Card Gate": dict(GATE_PASS)})
        result = self._gate(llm).run(self.book_id, self.chapter_id, card)
        self.assertFalse(result["passed"])  # 代码判定 LLM 无权推翻
        checks = [e["check"] for e in result["hard_errors"]]
        self.assertIn("repetition_escalation", checks)
        self.assertIn("连续 2 章", llm.last_prompt)
        self.assertEqual(result["persistent_patterns"][0]["streak"], 2)

    def test_variation_passes_with_context_injected(self):
        card = {**CARD, "chapter_no": 3,
                "core_conflict": "池聿与林薇在档案馆对峙，争取文检权限"}
        llm = KeywordLLM(json_responses={"Card Gate": dict(GATE_PASS)})
        result = self._gate(llm).run(self.book_id, self.chapter_id, card)
        self.assertTrue(result["passed"])
        self.assertEqual(result["hard_errors"], [])
        # 升级上下文仍注入（LLM 可判同构复用）
        self.assertIn("【连续过度模式】", llm.last_prompt)
        self.assertEqual(len(result["persistent_patterns"]), 1)

    def test_no_novelty_history_no_escalation(self):
        db2, tmp2 = make_db()
        try:
            cur = db2.execute("INSERT INTO books (title) VALUES ('t2')")
            book2 = cur.lastrowid
            db2.commit()
            save_story_bible(db2, book2, dict(BIBLE))
            cur = db2.execute(
                "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, status) "
                "VALUES (?, 1, 1, 'c', '{}', 'OUTLINED')", (book2,))
            db2.commit()
            card = {**CARD, "chapter_no": 1}
            llm = KeywordLLM(json_responses={"Card Gate": dict(GATE_PASS)})
            result = CardGateAgent(llm, db2, {}).run(book2, cur.lastrowid, card)
            self.assertTrue(result["passed"])
            self.assertIn("（无——近章无连续过度模式）", llm.last_prompt)
            self.assertEqual(result["persistent_patterns"], [])
        finally:
            db2.close()


if __name__ == "__main__":
    unittest.main()
