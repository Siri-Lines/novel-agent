"""V2.3 第一阶段 Card Gate 测试（LLM 全部走替身，不消耗 API）。

覆盖：合法卡放行 / 未授权能力与机制拦截 / power_system_change 完整授权 /
information_hidden 泄露 vs 自然暗示 / 时间 warning vs 硬矛盾 /
发动机重复（有价值 vs 空转）/ Hook 过度模式反馈 / 合理重复不误杀 /
Outline 重试闭环（一次失败二次成功 / 连续失败 CARD_GATE_FAILED）/ Writer 不被调用 /
结构化检查（时间字段缺失、自相矛盾、Bible 成员）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.card_gate import CardGateAgent
from core.pipeline import CardGateFailedError, Pipeline, PipelineRunner, Stage
from core.story_bible import save_story_bible
from database.db import init_db
from tests.fakes import GOOD_REVIEW, RecordingLLM, StaticLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_OK, GATE_FAIL, GATE_PASS

CONSISTENCY_OK = {"score": 90, "hard_conflicts": [], "warnings": [], "suggestions": []}
MEMORY = {
    "chapter_number": 1,
    "what_happened": ["林默典当焦虑获得护盾"],
    "character_states": [{"name": "张三", "emotion_state": "平静"}],
    "ability_state": {"current_abilities": ["焦虑护盾"], "locked_abilities": [],
                      "ability_limits": ["护盾持续时间短"], "next_unlock_conditions": [],
                      "emotions_lost": ["焦虑"]},
    "worldbuilding_added": [], "foreshadowing_added": [], "foreshadowing_paid": [],
    "unresolved_questions": [], "next_chapter_constraints": [],
    "repetition_memory": {"recurring_elements": [], "recent_story_patterns": [],
                          "repeated_elements_with_new_meaning": [], "overused_patterns": []},
    "foreshadowing_execution": [],
    "do_not_repeat": [],
}
NOVELTY = {
    "novelty_score": 85, "repetition_risk": "low", "structural_similarity": 35,
    "chapter_engine": {"engine_type": "discovery", "beats": ["发现线索"],
                       "structural_similarity_to_recent": 35,
                       "repeated_resolution_method": "", "risk": "low"},
    "overused_patterns": [], "recurring_elements": [],
    "acceptable_repetition": [], "new_story_value": [],
}

CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "consistency": {"pass_score": 80},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500},
    "card_gate": {"max_attempts": 2, "max_tokens": 1500, "temperature": 0.2},
}


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def make_chapter(db, card=None, chapter_no=1, with_bible=True):
    """建 book + bible + chapter（chapter_card 已落库），返回 book_id, chapter_id。"""
    cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
    book_id = cur.lastrowid
    if with_bible:
        save_story_bible(db, book_id, dict(BIBLE))
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, status) "
        "VALUES (?, 1, ?, '第一章', ?, 'OUTLINED')",
        (book_id, chapter_no, json.dumps(dict(card or CARD), ensure_ascii=False)),
    )
    db.commit()
    return book_id, cur.lastrowid


class TestCardGateChecks(unittest.TestCase):
    """CardGateAgent 判定逻辑（静态结构 + LLM 结果合并）。"""

    def _run(self, card, llm_result=None):
        db, _ = make_db()
        book_id, chapter_id = make_chapter(db, card)
        agent = CardGateAgent(StaticLLM(llm_result), db, CONFIG)
        out = agent.run(book_id, chapter_id, json.loads(
            db.execute("SELECT chapter_card FROM chapters WHERE id = ?",
                       (chapter_id,)).fetchone()["chapter_card"]))
        return db, out

    def test_legal_card_passes(self):
        db, out = self._run(CARD, {"passed": True, "hard_errors": [], "warnings": [],
                                   "suggestions": [], "retry_required": False,
                                   "feedback_for_outline": []})
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_errors"], [])
        self.assertFalse(out["retry_required"])
        row = db.execute("SELECT score, summary FROM reviews WHERE agent = 'card_gate'"
                         ).fetchone()
        self.assertEqual(row["score"], 100)
        self.assertIn("通过", row["summary"])
        db.close()

    def test_unauthorized_power_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [{"check": "power_authorization",
                             "description": "感知范围扩展未授权", "evidence": "x",
                             "fix_hint": "删"}],
            "warnings": [], "suggestions": [], "feedback_for_outline": [],
        })
        self.assertFalse(out["passed"])
        self.assertTrue(out["retry_required"])
        self.assertEqual(out["hard_errors"][0]["check"], "power_authorization")

    def test_unauthorized_mechanism_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [{"check": "mechanism_authorization",
                             "description": "小焦主动影响现实未授权", "evidence": "x",
                             "fix_hint": "删"}],
            "warnings": [], "suggestions": [], "feedback_for_outline": [],
        })
        self.assertFalse(out["passed"])
        self.assertEqual(out["hard_errors"][0]["check"], "mechanism_authorization")

    def test_full_power_system_change_authorization_passes(self):
        card = {**CARD, "power_system_change": {
            "change": "焦虑护盾可叠加一层", "why": "连续两次典当积累",
            "trigger": "两次典当之间不超过一天", "cost": "当天情绪感知迟钝",
            "duration": "临时", "limits": "每天最多叠加一次",
        }}
        _, out = self._run(card)
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_errors"], [])

    def test_information_hidden_direct_leak_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [{"check": "info_leak",
                             "description": "章卡要求妹妹直接说出真相", "evidence": "x",
                             "fix_hint": "改为行为暗示"}],
            "warnings": [], "suggestions": [], "feedback_for_outline": [],
        })
        self.assertFalse(out["passed"])
        self.assertEqual(out["hard_errors"][0]["check"], "info_leak")

    def test_information_hidden_natural_hint_passes(self):
        # 行为异常/微表情类暗示不构成泄露，LLM 无 hard_errors → 放行
        _, out = self._run(CARD, {"hard_errors": [], "warnings": [], "suggestions": [],
                                  "feedback_for_outline": []})
        self.assertTrue(out["passed"])

    def test_minor_time_implausibility_warns_not_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [],
            "warnings": [{"check": "time_contradiction",
                          "description": "下班后赶到典当行时间偏紧", "suggestion": "放宽为次日"}],
            "suggestions": [], "feedback_for_outline": [],
        })
        self.assertTrue(out["passed"])  # 轻微时间问题不 FAIL
        self.assertEqual(len(out["warnings"]), 1)

    def test_real_time_contradiction_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [{"check": "time_contradiction",
                             "description": "23:40 结束 10 分钟后跨城市行动", "evidence": "x",
                             "fix_hint": "改时间"}],
            "warnings": [], "suggestions": [], "feedback_for_outline": [],
        })
        self.assertFalse(out["passed"])

    def test_same_engine_with_new_value_warns_not_fails(self):
        _, out = self._run(CARD, {
            "hard_errors": [],
            "warnings": [{"check": "engine_repetition",
                          "description": "连续 discovery，但本章揭示关键关系变化，允许",
                          "suggestion": "保持发现带来的信息增量"}],
            "suggestions": [], "feedback_for_outline": [],
            "repetition_risk": "medium",
        })
        self.assertTrue(out["passed"])
        self.assertEqual(out["repetition_risk"], "medium")

    def test_same_engine_empty_beats_high_risk(self):
        _, out = self._run(CARD, {
            "hard_errors": [],
            "warnings": [{"check": "engine_repetition",
                          "description": "连续 discovery 且 beats 高度相似",
                          "suggestion": "更换发动机或注入新故事价值"}],
            "suggestions": [],
            "feedback_for_outline": ["调整本章 beats，增加关系变化或冲突升级"],
            "repetition_risk": "high",
        })
        self.assertTrue(out["passed"])  # 发动机问题不直接 FAIL
        self.assertEqual(out["repetition_risk"], "high")
        self.assertTrue(out["feedback_for_outline"])

    def test_overused_hook_gets_feedback(self):
        _, out = self._run(CARD, {
            "hard_errors": [],
            "warnings": [],
            "suggestions": [],
            "feedback_for_outline": ["上一章结尾已用'独自面对异常'，本章异常必须有陪伴或转为主动调查"],
        })
        self.assertTrue(out["passed"])
        self.assertIn("独自面对异常", out["feedback_for_outline"][0])

    def test_acceptable_repetition_not_failed(self):
        # 重复人物/意象/能力使用：LLM 无 hard_errors → 不拦截
        card = {**CARD, "foreshadowing_added": ["小焦再次出现"], "payoff": "护盾再现"}
        _, out = self._run(card, {"hard_errors": [], "warnings": [], "suggestions": [],
                                  "feedback_for_outline": []})
        self.assertTrue(out["passed"])


class TestStructuralChecks(unittest.TestCase):
    """零 token 结构化检查（直接调用 structural_check，不走 LLM）。"""

    def _agent(self):
        return CardGateAgent(None, None, {})

    def test_missing_time_fields_hard_error(self):
        card = {**CARD, "time_anchor": "", "previous_chapter_time": ""}
        out = self._agent().structural_check(BIBLE, card)
        checks = [e["check"] for e in out["hard_errors"]]
        self.assertIn("time_contradiction", checks)

    def test_no_new_power_contradiction_detected(self):
        card = {**CARD, "power_system_change": "无",
                "information_revealed": ["情绪可以具现", "主角获得新的感知维度"]}
        out = self._agent().structural_check(BIBLE, card)
        checks = [e["check"] for e in out["hard_errors"]]
        self.assertIn("internal_contradiction", checks)
        self.assertIn("新的感知", out["hard_errors"][0]["evidence"])

    def test_authorized_change_not_flagged(self):
        card = {**CARD, "power_system_change": {
            "change": "新能力：情绪共鸣", "why": "代价", "trigger": "x",
            "cost": "y", "duration": "临时", "limits": "z"}}
        out = self._agent().structural_check(BIBLE, card)
        self.assertEqual(out["hard_errors"], [])

    def test_unknown_character_warns_not_fails(self):
        card = {**CARD, "characters": ["张三", "李四"]}
        out = self._agent().structural_check(BIBLE, card)
        self.assertEqual(out["hard_errors"], [])
        self.assertTrue(any("李四" in w["description"] for w in out["warnings"]))

    def test_unknown_location_warns_not_fails(self):
        card = {**CARD, "locations": ["滨海市", "外星球"]}
        out = self._agent().structural_check(BIBLE, card)
        self.assertEqual(out["hard_errors"], [])
        self.assertTrue(any("外星球" in w["description"] for w in out["warnings"]))

    def test_legal_card_no_structural_errors(self):
        out = self._agent().structural_check(BIBLE, CARD)
        self.assertEqual(out["hard_errors"], [])
        self.assertEqual(out["warnings"], [])


class TestGateIntegration(unittest.TestCase):
    """合并判定与持久化。"""

    def test_structural_hard_error_overrides_llm_pass(self):
        db, _ = make_db()
        book_id, chapter_id = make_chapter(db, {**CARD, "time_anchor": ""})
        agent = CardGateAgent(StaticLLM(GATE_PASS), db, CONFIG)
        out = agent.run(book_id, chapter_id, {**CARD, "time_anchor": "",
                                              "chapter_no": 1})
        self.assertFalse(out["passed"])  # LLM 说通过，结构硬错误仍拦截
        row = db.execute("SELECT score FROM reviews WHERE agent = 'card_gate'").fetchone()
        self.assertEqual(row["score"], 0)
        db.close()

    def test_gate_review_persisted_with_attempt(self):
        db, _ = make_db()
        book_id, chapter_id = make_chapter(db)
        agent = CardGateAgent(StaticLLM(GATE_PASS), db, CONFIG)
        out = agent.run(book_id, chapter_id, dict(CARD), attempt=1)
        stored = json.loads(db.execute(
            "SELECT issues FROM reviews WHERE agent = 'card_gate'").fetchone()["issues"])
        self.assertEqual(stored["attempt"], 1)
        self.assertTrue(out["passed"])
        db.close()

    def test_recent_novelty_aggregates_previous_chapters(self):
        db, _ = make_db()
        book_id, chapter_id = make_chapter(db)  # 第 1 章
        db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, 'novelty', 85, ?, 'x')",
            (book_id, chapter_id, json.dumps(NOVELTY, ensure_ascii=False)),
        )
        db.commit()
        agent = CardGateAgent(StaticLLM(GATE_PASS), db, CONFIG)
        text = agent.recent_novelty(book_id, 2)
        self.assertIn("discovery", text)
        self.assertIn("overused_patterns", text)
        self.assertEqual(agent.recent_novelty(book_id, 1), "（无，本章为第一章或此前无 Novelty 数据）")
        db.close()


class TestOutlineRetryLoop(unittest.TestCase):
    """Outline 重试闭环：失败反馈 → 重新生成 → 二次失败 CARD_GATE_FAILED，Writer 不被调用。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        cur = self.db.execute(
            "INSERT INTO books (title, idea, story_bible, status) VALUES ('测试', '{}', ?, 'CONSISTENCY_CHECK')",
            (json.dumps(BIBLE, ensure_ascii=False),),
        )
        self.book_id = cur.lastrowid
        cur = self.db.execute(
            "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
            "VALUES (?, 1, 1, '第一章', ?, '# 第一章正文', 'DRAFT')",
            (self.book_id, json.dumps(CARD, ensure_ascii=False)),
        )
        self.db.commit()
        self.chapter1_id = cur.lastrowid

    def tearDown(self):
        self.db.close()

    def _runner(self, llm):
        return PipelineRunner(self.db, llm, CONFIG)

    def test_retry_then_pass_enters_writer(self):
        card2 = {**CARD, "title": "觉醒修正版", "elapsed_days": 0.1}
        llm = RecordingLLM(
            json_responses=[dict(CARD), dict(GATE_FAIL), card2, dict(GATE_PASS),
                            dict(COMPLIANCE_OK), dict(GOOD_REVIEW), dict(CONSISTENCY_OK),
                            dict(MEMORY), dict(NOVELTY)],
            chat_responses=["# 第二章正文"],
        )
        result = self._runner(llm).produce_next_chapter(self.book_id, 2)
        self.assertEqual(result["card_gate_attempts"], 2)
        self.assertTrue(result["card_gate"]["passed"])
        self.assertEqual(result["content"], "# 第二章正文")
        # 重试时失败原因已注入 Outline Prompt
        self.assertIn("power_authorization", llm.json_prompts[2])
        self.assertIn("hard_errors", llm.json_prompts[2])
        # 重试更新同一章节行，不产生孤儿行
        rows = self.db.execute(
            "SELECT id, title FROM chapters WHERE book_id = ? AND chapter_no = 2",
            (self.book_id,)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "觉醒修正版")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) AS c FROM reviews WHERE agent = 'card_gate'").fetchone()["c"], 2)

    def test_two_failures_raises_card_gate_failed(self):
        llm = RecordingLLM(
            json_responses=[dict(CARD), dict(GATE_FAIL), dict(CARD), dict(GATE_FAIL)],
            chat_responses=[],
        )
        with self.assertRaises(CardGateFailedError) as ctx:
            self._runner(llm).produce_next_chapter(self.book_id, 2)
        self.assertEqual(len(ctx.exception.attempts), 2)
        row = self.db.execute(
            "SELECT status FROM chapters WHERE book_id = ? AND chapter_no = 2",
            (self.book_id,)).fetchone()
        self.assertEqual(row["status"], "CARD_GATE_FAILED")

    def test_writer_not_called_when_gate_fails(self):
        llm = RecordingLLM(
            json_responses=[dict(CARD), dict(GATE_FAIL), dict(CARD), dict(GATE_FAIL)],
            chat_responses=[],
        )
        with self.assertRaises(CardGateFailedError):
            self._runner(llm).produce_next_chapter(self.book_id, 2)
        self.assertEqual(llm.chat_prompts, [])  # Writer 一次都没被调用
        row = self.db.execute(
            "SELECT content FROM chapters WHERE book_id = ? AND chapter_no = 2",
            (self.book_id,)).fetchone()
        self.assertIsNone(row["content"])

    def test_generate_chapter_card_runs_gate_for_chapter1(self):
        """第一章路径（generate_chapter_card）同样经过 Card Gate。"""
        book_id = self.db.execute(
            "INSERT INTO books (title, idea, story_bible, status) VALUES ('新书', '{}', ?, 'WORLD_BUILT')",
            (json.dumps(BIBLE, ensure_ascii=False),),
        ).lastrowid
        self.db.commit()
        llm = RecordingLLM(json_responses=[dict(CARD), dict(GATE_PASS)])
        runner = PipelineRunner(self.db, llm, CONFIG)
        chapter_id, card = runner.generate_chapter_card(book_id, 1)
        self.assertEqual(card["title"], "觉醒")
        gate = json.loads(self.db.execute(
            "SELECT issues FROM reviews WHERE chapter_id = ? AND agent = 'card_gate'",
            (chapter_id,)).fetchone()["issues"])
        self.assertTrue(gate["passed"])
        self.assertEqual(runner.pipeline.current_stage(book_id), Stage.OUTLINED)


if __name__ == "__main__":
    unittest.main()
