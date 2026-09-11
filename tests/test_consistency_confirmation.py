"""V2.4 B0：Consistency 硬冲突二次确认测试（LLM 走 tests.fakes 替身，不消耗 API）。

语义约定：
- 初检产出 hard_conflict_candidates（初检保持敏感）；
- 二次确认只能 confirmed_hard / downgrade_warning，禁止发明候选之外的新 HARD；
- final hard_conflicts 只含确认条目，passed 只看 final hard_conflicts；
- 确认输出不可用或漏判时 fail-closed（该候选维持 HARD），不因确认失败放行；
- confirmed_hard 必须给出非空 canonical_reference（无依据=未证明=降级）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.consistency_agent import ConsistencyAgent
from core.story_bible import save_story_bible
from database.db import init_db
from tests.fakes import KeywordLLM
from tests.fixtures import BIBLE, CARD, CONFIRMATION_CONFIRM, CONFIRMATION_DOWNGRADE


def make_chapter(db):
    cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
    book_id = cur.lastrowid
    save_story_bible(db, book_id, dict(BIBLE))
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, '# 正文', 'DRAFT')",
        (book_id, json.dumps(CARD, ensure_ascii=False)),
    )
    db.commit()
    return book_id, cur.lastrowid


def candidate(c_type, description="某冲突描述"):
    return [{"type": c_type, "description": description, "suggestion": "改"}]


def first_pass(hard):
    return {"score": 82, "hard_conflicts": hard, "warnings": [], "suggestions": []}


class ConfirmationTestCase(unittest.TestCase):
    """共用装配：初检关键词'一致性审查员'，确认关键词'硬冲突二次确认'。"""

    def _run(self, hard, confirmation=None):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        _, chapter_id = make_chapter(db)
        responses = {"一致性审查员": first_pass(hard)}
        if confirmation is not None:
            responses["硬冲突二次确认"] = confirmation
        agent = ConsistencyAgent(
            KeywordLLM(responses), db, {"consistency": {"pass_score": 80}}
        )
        out = agent.run(chapter_id)
        row = db.execute(
            "SELECT * FROM reviews WHERE chapter_id = ? AND agent = 'consistency'",
            (chapter_id,),
        ).fetchone()
        return db, out, row


class TestConfirmedHard(ConfirmationTestCase):
    def test_canonical_fact_contradiction_confirmed_hard(self):
        db, out, _ = self._run(candidate("人物设定冲突"), dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        self.assertEqual(len(out["hard_conflicts"]), 1)
        self.assertEqual(len(out["confirmed_hard_conflicts"]), 1)
        self.assertEqual(out["downgraded_to_warnings"], [])
        self.assertEqual(len(out["hard_conflict_candidates"]), 1)
        db.close()

    def test_ability_boundary_confirmed_hard(self):
        db, out, _ = self._run(candidate("能力越界"), dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        self.assertEqual(out["hard_conflicts"][0]["type"], "能力越界")
        self.assertEqual(out["hard_conflicts"][0]["confirmation"], "confirmed_hard")
        db.close()

    def test_time_anchor_contradiction_confirmed_hard(self):
        db, out, _ = self._run(candidate("时间线"), dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        db.close()

    def test_identity_fact_contradiction_confirmed_hard(self):
        db, out, _ = self._run(candidate("身份事实矛盾"), dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        db.close()


class TestDowngradeToWarning(ConfirmationTestCase):
    def test_weak_foreshadow_downgraded_to_warning(self):
        db, out, _ = self._run(candidate("伏笔"), dict(CONFIRMATION_DOWNGRADE))
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_conflicts"], [])
        downgraded = out["downgraded_to_warnings"]
        self.assertEqual(len(downgraded), 1)
        self.assertTrue(downgraded[0]["downgraded_from_hard"])
        self.assertIn(downgraded[0], out["warnings"])
        db.close()

    def test_strong_but_explainable_ability_downgraded(self):
        db, out, _ = self._run(candidate("能力表现偏强"), dict(CONFIRMATION_DOWNGRADE))
        self.assertTrue(out["passed"])
        self.assertEqual(len(out["downgraded_to_warnings"]), 1)
        db.close()

    def test_low_tension_downgraded(self):
        db, out, _ = self._run(candidate("张力不足"), dict(CONFIRMATION_DOWNGRADE))
        self.assertTrue(out["passed"])
        db.close()

    def test_author_intent_speculation_not_hard(self):
        db, out, _ = self._run(candidate("推测作者意图"), dict(CONFIRMATION_DOWNGRADE))
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_conflicts"], [])
        db.close()

    def test_confirmed_without_canonical_reference_downgraded(self):
        # 判定 confirmed 但无具体依据 = 未证明 = 降级（不因确认器断言而放行 HARD）
        confirmation = {
            "judgments": [{
                "candidate_index": 1,
                "confirmation": "confirmed_hard",
                "canonical_reference": "无",
                "evidence_in_chapter": "正文：某段落",
                "reason": "感觉矛盾",
            }],
            "confirmation_summary": "",
        }
        db, out, _ = self._run(candidate("人物"), confirmation)
        self.assertTrue(out["passed"])
        self.assertEqual(len(out["downgraded_to_warnings"]), 1)
        db.close()


class TestConfirmationGuardrails(ConfirmationTestCase):
    def test_all_candidates_downgraded_final_pass(self):
        hard = candidate("伏笔", "伏笔太弱") + candidate("张力", "张力不足")
        confirmation = {
            "judgments": [
                {"candidate_index": 1, "confirmation": "downgrade_warning",
                 "canonical_reference": "无", "evidence_in_chapter": "", "reason": "质量判断"},
                {"candidate_index": 2, "confirmation": "downgrade_warning",
                 "canonical_reference": "无", "evidence_in_chapter": "", "reason": "质量判断"},
            ],
            "confirmation_summary": "全部降级",
        }
        db, out, _ = self._run(hard, confirmation)
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_conflicts"], [])
        self.assertEqual(len(out["downgraded_to_warnings"]), 2)
        db.close()

    def test_confirmation_cannot_invent_new_hard(self):
        # 候选之外（candidate_index=99）的确认条目必须被忽略，不得成为 HARD
        confirmation = {
            "judgments": [
                {"candidate_index": 1, "confirmation": "downgrade_warning",
                 "canonical_reference": "无", "evidence_in_chapter": "", "reason": "质量判断"},
                {"candidate_index": 99, "confirmation": "confirmed_hard",
                 "canonical_reference": "事实 X", "evidence_in_chapter": "正文 Y",
                 "reason": "确认器新发明的问题"},
            ],
            "confirmation_summary": "含越界条目",
        }
        db, out, _ = self._run(candidate("伏笔"), confirmation)
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_conflicts"], [])
        self.assertIn("越界", out["confirmation_summary"])
        db.close()

    def test_missing_judgment_fails_closed(self):
        # 确认器漏判某条候选 → 该候选维持 HARD（fail-closed，不因漏判放行）
        confirmation = {
            "judgments": [
                {"candidate_index": 2, "confirmation": "downgrade_warning",
                 "canonical_reference": "无", "evidence_in_chapter": "", "reason": "质量判断"},
            ],
            "confirmation_summary": "漏判 1 条",
        }
        hard = candidate("人物") + candidate("伏笔")
        db, out, _ = self._run(hard, confirmation)
        self.assertFalse(out["passed"])
        self.assertEqual(len(out["hard_conflicts"]), 1)
        self.assertEqual(out["hard_conflicts"][0]["type"], "人物")
        db.close()

    def test_unusable_confirmation_fails_closed(self):
        # 确认输出不可用（无 judgments）→ 全部候选维持 HARD，不因此放行
        db, out, _ = self._run(candidate("人物"), {})
        self.assertFalse(out["passed"])
        self.assertEqual(len(out["hard_conflicts"]), 1)
        self.assertIn("不可用", out["confirmation_summary"])
        db.close()

    def test_no_candidates_skips_confirmation(self):
        # 无候选 → 不触发二次确认：KeywordLLM 未配置确认关键词，若误调用会直接抛错
        db, out, row = self._run([], confirmation=None)
        self.assertTrue(out["passed"])
        self.assertEqual(out["hard_conflict_candidates"], [])
        self.assertEqual(out["confirmed_hard_conflicts"], [])
        self.assertEqual(out["downgraded_to_warnings"], [])
        self.assertIn("未触发", out["confirmation_summary"])
        stored = json.loads(row["issues"])
        self.assertEqual(stored["hard_conflict_candidates"], [])
        db.close()

    def test_review_records_candidates_and_final(self):
        db, out, row = self._run(candidate("伏笔"), dict(CONFIRMATION_DOWNGRADE))
        stored = json.loads(row["issues"])
        self.assertEqual(len(stored["hard_conflict_candidates"]), 1)
        self.assertEqual(stored["hard_conflict_candidates"][0]["type"], "伏笔")
        self.assertEqual(stored["confirmed_hard_conflicts"], [])
        self.assertEqual(len(stored["downgraded_to_warnings"]), 1)
        self.assertEqual(stored["hard_conflicts"], [])
        self.assertTrue(stored["passed"])
        self.assertIn("候选 1 个", row["summary"])
        self.assertIn("降级 1 个", row["summary"])
        db.close()


if __name__ == "__main__":
    unittest.main()
