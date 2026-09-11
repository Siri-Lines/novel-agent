"""V2.7 策略1 时间线代码化测试（纯算术，零 LLM、零 API）。

覆盖：坐标校验各分支 / Card Gate 结构化预检接入 / Gate 二连败最小冲突集 /
Outline 注入上一章时间坐标。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.card_gate import CardGateAgent
from agents.outline_agent import OutlineAgent
from core.pipeline import CardGateFailedError, PipelineRunner, Stage, summarize_gate_conflicts
from core.story_bible import save_story_bible
from core.timeline import coord_text, time_coord, validate_timeline
from database.db import init_db
from tests.fakes import ScriptedLLM, StaticLLM
from tests.fixtures import BIBLE, CARD, GATE_FAIL

CONFIG = {
    "pipeline": {"allow_fallback": True},
    "writing": {"target_words": 300, "min_words": 100, "max_words": 5000},
    "card_gate": {"max_attempts": 2, "max_tokens": 1500, "temperature": 0.2},
}


def _card(**overrides):
    return {**CARD, **overrides}


class TestValidateTimeline(unittest.TestCase):
    def test_valid_first_chapter(self):
        self.assertEqual(validate_timeline(None, _card()), [])

    def test_missing_fields_reported(self):
        card = {k: v for k, v in CARD.items() if k not in ("elapsed_days", "duration_hours")}
        errors = validate_timeline(None, card)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(e["check"] == "time_contradiction" for e in errors))
        self.assertIn("elapsed_days", errors[0]["description"])

    def test_non_numeric_fields_reported(self):
        errors = validate_timeline(None, _card(elapsed_days="第二天", duration_hours=2))
        self.assertEqual(len(errors), 1)
        self.assertIn("非数值", errors[0]["description"])

    def test_zero_or_negative_duration_reported(self):
        errors = validate_timeline(None, _card(duration_hours=0))
        self.assertEqual(len(errors), 1)
        self.assertIn("正数", errors[0]["description"])

    def test_negative_elapsed_days_reported(self):
        errors = validate_timeline(None, _card(elapsed_days=-1))
        self.assertEqual(len(errors), 1)
        self.assertIn("负", errors[0]["description"])

    def test_backwards_time_is_hard_error(self):
        prev = _card(elapsed_days=2, duration_hours=12)  # 上一章结束于第 2.5 天
        cur = _card(elapsed_days=1, duration_hours=2)    # 本章却从第 1 天开始
        errors = validate_timeline(prev, cur)
        self.assertEqual(len(errors), 1)
        self.assertIn("时间倒流", errors[0]["description"])
        self.assertIn("fix_hint", errors[0])
        self.assertIn("2.5", errors[0]["description"])

    def test_sequential_chapter_passes(self):
        prev = _card(elapsed_days=2, duration_hours=12)
        cur = _card(elapsed_days=2.5, duration_hours=2)  # 紧接上一章结束
        self.assertEqual(validate_timeline(prev, cur), [])

    def test_time_jump_forward_passes(self):
        # 网文允许跳时间：间隔大不算错误
        prev = _card(elapsed_days=0, duration_hours=2)
        cur = _card(elapsed_days=30, duration_hours=1)
        self.assertEqual(validate_timeline(prev, cur), [])

    def test_prev_card_without_coord_is_skipped(self):
        prev = {"chapter_no": 1, "time_anchor": "深夜"}  # 旧格式章卡
        self.assertEqual(validate_timeline(prev, _card()), [])

    def test_time_coord_reader(self):
        self.assertEqual(time_coord(_card()), (0.0, 2.0))
        self.assertIsNone(time_coord(_card(elapsed_days="次日")))
        self.assertIsNone(time_coord({"elapsed_days": 1}))

    def test_coord_text(self):
        text = coord_text(_card(elapsed_days=1, duration_hours=12))
        self.assertIn("elapsed_days=1", text)
        self.assertIn("本章结束坐标=1.5 天", text)
        self.assertIn("无法做算术衔接校验", coord_text({"time_anchor": "x"}))


class TestCardGateTimelineIntegration(unittest.TestCase):
    def _gate(self, card, prev_card=None):
        agent = CardGateAgent(None, None, {})
        return agent.structural_check(dict(BIBLE), card, prev_card=prev_card)

    def test_legal_card_no_timeline_errors(self):
        out = self._gate(_card())
        self.assertEqual(out["hard_errors"], [])

    def test_backwards_time_structural_hard_error(self):
        prev = _card(elapsed_days=3, duration_hours=24)
        cur = _card(elapsed_days=2, duration_hours=2)
        out = self._gate(cur, prev_card=prev)
        checks = [e["check"] for e in out["hard_errors"]]
        self.assertIn("time_contradiction", checks)

    def test_missing_coord_fields_structural_hard_error(self):
        card = {k: v for k, v in CARD.items() if k != "elapsed_days"}
        out = self._gate(card)
        self.assertTrue(any("elapsed_days" in e["description"] for e in out["hard_errors"]))


class TestGateConflictSummary(unittest.TestCase):
    def test_summarize_dedupes_across_attempts(self):
        gate1 = {"attempt": 1, "hard_errors": [
            {"check": "time_contradiction", "description": "时间倒流",
             "evidence": "x", "fix_hint": "改坐标"},
            {"check": "power_authorization", "description": "未授权能力",
             "evidence": "y", "fix_hint": "删除"},
        ]}
        gate2 = {"attempt": 2, "hard_errors": [
            {"check": "time_contradiction", "description": "时间倒流",
             "evidence": "x2", "fix_hint": "改坐标"},
        ]}
        summary = summarize_gate_conflicts([gate1, gate2])
        self.assertEqual(len(summary), 2)
        descs = {s["description"] for s in summary}
        self.assertEqual(descs, {"时间倒流", "未授权能力"})

    def test_double_failure_error_carries_conflict_summary(self):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
        book_id = cur.lastrowid
        save_story_bible(db, book_id, dict(BIBLE))

        runner = PipelineRunner(db, ScriptedLLM(json_responses=[
            dict(CARD), dict(GATE_FAIL), dict(CARD), dict(GATE_FAIL),
        ]), CONFIG)
        runner.pipeline.set_stage(book_id, Stage.WORLD_BUILT)
        with self.assertRaises(CardGateFailedError) as ctx:
            runner.generate_chapter_card(book_id, chapter_no=1)
        e = ctx.exception
        self.assertEqual(len(e.attempts), 2)
        self.assertTrue(e.conflict_summary)
        self.assertIn("章卡设计了未经授权的感知扩展",
                      {s["description"] for s in e.conflict_summary})
        row = db.execute(
            "SELECT status FROM chapters WHERE book_id = ?", (book_id,)
        ).fetchone()
        self.assertEqual(row["status"], "CARD_GATE_FAILED")
        db.close()


class TestOutlineCoordInjection(unittest.TestCase):
    def test_outline_prompt_contains_prev_coord(self):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
        book_id = cur.lastrowid
        save_story_bible(db, book_id, dict(BIBLE))
        # 第 1 章落库（带坐标），生成第 2 章时应注入坐标文本
        db.execute(
            "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, status) "
            "VALUES (?, 1, 1, '第一章', ?, 'OUTLINED')",
            (book_id, json.dumps(_card(elapsed_days=0, duration_hours=2),
                                 ensure_ascii=False)),
        )
        db.commit()

        captured = {}

        class CaptureLLM(StaticLLM):
            def chat_json(self, messages, **kwargs):
                captured["prompt"] = " ".join(str(m["content"]) for m in messages)
                return dict(_card(chapter_no=2, elapsed_days=0.1, duration_hours=2))

        OutlineAgent(CaptureLLM(), db, CONFIG).run(book_id, chapter_no=2)
        self.assertIn("上一章时间坐标", captured["prompt"])
        self.assertIn("elapsed_days=0", captured["prompt"])
        self.assertIn("本章结束坐标=0.08333", captured["prompt"])
        db.close()

    def test_first_chapter_coord_hint(self):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
        book_id = cur.lastrowid
        save_story_bible(db, book_id, dict(BIBLE))

        captured = {}

        class CaptureLLM(StaticLLM):
            def chat_json(self, messages, **kwargs):
                captured["prompt"] = " ".join(str(m["content"]) for m in messages)
                return dict(_card())

        OutlineAgent(CaptureLLM(), db, CONFIG).run(book_id, chapter_no=1)
        self.assertIn("本章为第一章", captured["prompt"])
        db.close()


if __name__ == "__main__":
    unittest.main()
