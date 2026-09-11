"""V2.4 Phase A Card Compliance 测试：三档判定组装 / 确定性越权扫描 / 落库 / 不阻断 / Writer 边界。

单元测试只验证字段契约与行为隔离（LLM 替身，零 API 消耗）；
三档语义判定的真实质量由真机验证。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

from agents.editor_agent import EditorAgent
from agents.writer_agent import WriterAgent
from core.pipeline import PipelineRunner
from database.db import init_db
from tests.fakes import GOOD_REVIEW, RecordingLLM, ScriptedLLM, StaticLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_FAIL, COMPLIANCE_OK, GATE_PASS

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "consistency": {"pass_score": 80},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500},
}

CONSISTENCY_OK = {"score": 90, "hard_conflicts": [], "warnings": [], "suggestions": []}
NOVELTY_OK = {"novelty_score": 85, "repetition_risk": "low",
              "chapter_engine": {"engine_type": "discovery"}}
MEMORY_OK = {"chapter_number": 1, "what_happened": ["x"]}

CARD_NO_NEW_POWER = {**CARD, "power_system_change": "无新增能力"}
CARD_AUTHORIZED = dict(CARD)  # power_system_change 已授权首次具现


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def setup_book(db, status="WRITING", card=None, content="# 初稿正文"):
    cur = db.execute(
        "INSERT INTO books (title, idea, story_bible, status) VALUES ('测试', '{}', ?, ?)",
        (json.dumps(BIBLE, ensure_ascii=False), status),
    )
    book_id = cur.lastrowid
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, ?, 'DRAFT')",
        (book_id, json.dumps(card or CARD, ensure_ascii=False), content),
    )
    db.commit()
    return book_id, cur.lastrowid


class TestComplianceComposition(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_book(self.db)

    def tearDown(self):
        self.db.close()

    def _run(self, llm_result, content=None, card=None):
        if card is not None or content is not None:
            db2, tmp2 = make_db()
            self.addCleanup(db2.close)
            _, cid = setup_book(db2, card=card, content=content or "# 初稿正文")
            return EditorAgent(StaticLLM(llm_result), db2, CONFIG).check_card_compliance(cid)
        return EditorAgent(StaticLLM(llm_result), self.db, CONFIG).check_card_compliance(
            self.chapter_id)

    def test_fully_compliant_passes(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "unmentioned", "reason": "正文未涉及"}],
            "unauthorized_expansions": [], "missing_required_beats": []})
        self.assertTrue(out["card_compliance"]["passed"])
        self.assertEqual(out["card_compliance"]["violations"], [])

    def test_unmentioned_passes(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "unmentioned", "reason": "r"}]})
        self.assertTrue(out["card_compliance"]["passed"])

    def test_implied_passes(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "implied",
             "reason": "妹妹欲言又止，属于自然行为暗示"}]})
        self.assertTrue(out["card_compliance"]["passed"])

    def test_narration_leak_fails(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "leaked",
             "reason": "旁白用确定结论句说出隐藏事实"}]})
        cc = out["card_compliance"]
        self.assertFalse(cc["passed"])
        self.assertEqual(cc["hidden_info_leaks"][0]["item"], "妹妹的秘密")
        self.assertEqual(cc["violations"][0]["type"], "hidden_info_leak")

    def test_dialogue_leak_fails(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "管理局的来历", "status": "leaked",
             "reason": "角色对白直接说出真相"}]})
        self.assertFalse(out["card_compliance"]["passed"])

    def test_monologue_leak_fails(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "leaked",
             "reason": "内心独白写成确定结论"}]})
        self.assertFalse(out["card_compliance"]["passed"])

    def test_keyword_appears_but_implied_passes(self):
        out = self._run({"hidden_info_assessment": [
            {"item": "妹妹的秘密", "status": "implied",
             "reason": "正文出现了关键词，但语义仍是怀疑形态"}]})
        self.assertTrue(out["card_compliance"]["passed"])

    def test_structural_unauthorized_power_detected(self):
        out = self._run({}, card=CARD_NO_NEW_POWER,
                        content="他获得了一种新的感知方式，看清了对方的情绪。")
        cc = out["card_compliance"]
        self.assertFalse(cc["passed"])
        self.assertTrue(any("新的感知" in e for e in cc["unauthorized_expansions"]))
        self.assertEqual(cc["violations"][0]["type"], "unauthorized_expansion")

    def test_authorized_power_not_flagged(self):
        out = self._run({}, card=CARD_AUTHORIZED,
                        content="他具现出武器，这是他的新能力。")
        self.assertEqual(out["card_compliance"]["unauthorized_expansions"], [])
        self.assertTrue(out["card_compliance"]["passed"])

    def test_structural_unauthorized_mechanism_detected(self):
        out = self._run({}, card=CARD_NO_NEW_POWER,
                        content="护盾突然获得了新的道具功能。")
        self.assertTrue(any("新的道具功能" in e for e in
                            out["card_compliance"]["unauthorized_expansions"]))

    def test_main_event_ok_passes(self):
        out = self._run({"missing_required_beats": []})
        self.assertTrue(out["card_compliance"]["passed"])

    def test_main_event_missing_is_violation(self):
        out = self._run({"missing_required_beats": ["main_event 未发生：正文没有具现武器"]})
        cc = out["card_compliance"]
        self.assertFalse(cc["passed"])
        self.assertEqual(cc["violations"][0]["type"], "missing_required_beat")

    def test_payoff_missing_is_violation(self):
        out = self._run({"missing_required_beats": ["payoff 未兑现：爽点缺失"]})
        self.assertFalse(out["card_compliance"]["passed"])

    def test_compliance_persisted(self):
        EditorAgent(StaticLLM(COMPLIANCE_OK), self.db, CONFIG).check_card_compliance(
            self.chapter_id)
        row = self.db.execute(
            "SELECT score, issues, summary FROM reviews WHERE agent = 'card_compliance'"
        ).fetchone()
        self.assertEqual(row["score"], 100)
        stored = json.loads(row["issues"])
        self.assertTrue(stored["card_compliance"]["passed"])
        self.assertIn("hidden_info_assessment", stored)
        self.assertIn("通过", row["summary"])
        EditorAgent(StaticLLM(COMPLIANCE_FAIL), self.db, CONFIG).check_card_compliance(
            self.chapter_id)
        rows = self.db.execute(
            "SELECT score FROM reviews WHERE agent = 'card_compliance' ORDER BY id"
        ).fetchall()
        self.assertEqual([r["score"] for r in rows], [100, 0])


class TestComplianceStructuralCheck(unittest.TestCase):
    def test_authorized_card_no_scan(self):
        out = EditorAgent._compliance_structural_check(CARD_AUTHORIZED, "出现新能力也没关系")
        self.assertEqual(out["unauthorized_expansions"], [])

    def test_no_new_power_card_scans_content(self):
        out = EditorAgent._compliance_structural_check(
            CARD_NO_NEW_POWER, "他觉醒了新的具现方式。")
        self.assertEqual(len(out["unauthorized_expansions"]), 1)

    def test_scan_capped_per_pattern(self):
        content = "新的感知。" * 5
        out = EditorAgent._compliance_structural_check(CARD_NO_NEW_POWER, content)
        self.assertEqual(len(out["unauthorized_expansions"]), 3)


class TestComplianceDoesNotBlock(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()

    def tearDown(self):
        self.db.close()

    def test_failure_does_not_block_production(self):
        book_id, _ = setup_book(self.db, status="CONSISTENCY_CHECK")
        llm = ScriptedLLM(
            json_responses=[{**CARD, "elapsed_days": 0.1}, dict(GATE_PASS), dict(COMPLIANCE_FAIL),
                            dict(GOOD_REVIEW), dict(CONSISTENCY_OK),
                            dict(MEMORY_OK), dict(NOVELTY_OK)],
            chat_responses=["# 第二章正文"],
        )
        result = PipelineRunner(self.db, llm, CONFIG).produce_next_chapter(book_id, 2)
        self.assertEqual(result["chapter_no"], 2)
        cc = result["edit"]["compliance"]["card_compliance"]
        self.assertFalse(cc["passed"])
        self.assertTrue(cc["hidden_info_leaks"])
        # 流程照常推进：正文落库、Editor/Consistency 正常、阶段照常
        ch2 = self.db.execute(
            "SELECT content FROM chapters WHERE book_id = ? AND chapter_no = 2",
            (book_id,)).fetchone()
        self.assertEqual(ch2["content"], "# 第二章正文")
        self.assertTrue(result["consistency"]["passed"])


class TestWriterBoundary(unittest.TestCase):
    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_book(self.db)

    def tearDown(self):
        self.db.close()

    def _write_with_recording(self, card=None):
        db, tmp = make_db()
        self.addCleanup(db.close)
        _, cid = setup_book(db, card=card or CARD)
        llm = RecordingLLM(chat_responses=["# 正文"])
        WriterAgent(llm, db, CONFIG).run(cid)
        return llm.chat_prompts[0]

    def test_writer_prompt_contains_boundary_single_call(self):
        prompt = self._write_with_recording()
        self.assertIn("本章隐藏信息执行边界", prompt)
        self.assertIn("妹妹的秘密", prompt)
        self.assertIn("可以让读者怀疑，不能让正文替读者确认", prompt)

    def test_boundary_empty_when_no_hidden_info(self):
        card = {**CARD, "information_hidden": []}
        prompt = self._write_with_recording(card=card)
        self.assertIn("（本章无隐藏信息约束）", prompt)

    def test_rewrite_prompt_contains_boundary(self):
        llm = RecordingLLM(chat_responses=["# 重写"])
        writer = WriterAgent(llm, self.db, CONFIG)
        writer.rewrite(self.chapter_id, {"problems": ["开头拖沓"]})
        self.assertIn("本章隐藏信息执行边界", llm.chat_prompts[0])


class TestPromptContract(unittest.TestCase):
    """宽容纪律必须固化在模板文本中（防回归）。"""

    def test_compliance_template_tolerance_rules(self):
        data = yaml.safe_load((PROMPTS_DIR / "editor.yaml").read_text(encoding="utf-8"))
        text = data["compliance_system"]
        self.assertIn("不是文学警察", text)
        self.assertIn("可以让读者怀疑，不能让正文替读者确认", text)
        self.assertIn("unmentioned|implied|leaked", text)
        self.assertIn("折痕", text)  # 文学化执行算落地的示例
        self.assertIn("不评价文笔", text)
        self.assertIn("直接采信", text)  # 结构化预检结果不可推翻

    def test_writer_template_has_boundary_placeholder(self):
        data = yaml.safe_load((PROMPTS_DIR / "writer.yaml").read_text(encoding="utf-8"))
        self.assertIn("$hidden_info_boundary", data["user"])
        self.assertIn("$hidden_info_boundary", data["rewrite_user"])


if __name__ == "__main__":
    unittest.main()
