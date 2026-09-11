"""ConsistencyAgent 测试：passed 只由 hard_conflicts 决定（LLM 走 tests.fakes 替身，不消耗 API）。"""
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
from tests.fixtures import BIBLE, CARD, CONFIRMATION_CONFIRM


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


class TestConsistencyAgent(unittest.TestCase):
    def _run(self, result, confirmation=None):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        _, chapter_id = make_chapter(db)
        responses = {"一致性审查员": result}
        if confirmation is not None:
            responses["硬冲突二次确认"] = confirmation
        agent = ConsistencyAgent(
            KeywordLLM(responses), db, {"consistency": {"pass_score": 80}}
        )
        out = agent.run(chapter_id)
        row = db.execute(
            "SELECT * FROM reviews WHERE chapter_id = ?", (chapter_id,)
        ).fetchone()
        return db, out, row

    def test_no_conflicts_passes_even_with_warnings(self):
        db, out, row = self._run({
            "score": 90, "hard_conflicts": [],
            "warnings": [{"type": "时间线", "description": "移动时间偏紧", "suggestion": ""}],
            "suggestions": [],
        })
        self.assertTrue(out["passed"])
        self.assertEqual(row["score"], 90)
        self.assertEqual(row["agent"], "consistency")
        db.close()

    def test_hard_conflict_fails(self):
        db, out, _ = self._run({
            "score": 88, "hard_conflicts": [{"type": "人物", "description": "矛盾", "suggestion": "改"}],
            "warnings": [], "suggestions": [],
        }, dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        db.close()

    def test_weak_foreshadow_is_not_hard_conflict(self):
        # "伏笔太弱"属于质量判断 → 记入 warnings，不导致失败
        db, out, _ = self._run({
            "score": 85, "hard_conflicts": [],
            "warnings": [{"type": "伏笔", "description": "母亲身影伏笔太弱", "suggestion": ""}],
            "suggestions": [],
        })
        self.assertTrue(out["passed"])
        db.close()

    def test_quality_issue_not_hard_conflict(self):
        # "文风质量不足" → suggestions，不导致失败
        db, out, _ = self._run({
            "score": 82, "hard_conflicts": [],
            "warnings": [], "suggestions": ["文风可以更紧凑"],
        })
        self.assertTrue(out["passed"])
        db.close()

    def test_time_contradiction_is_hard_conflict(self):
        db, out, _ = self._run({
            "score": 75, "hard_conflicts": [{"type": "时间线", "description": "同一时间出现在两处", "suggestion": ""}],
            "warnings": [], "suggestions": [],
        }, dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        db.close()

    def test_locked_ability_violation_is_hard_conflict(self):
        db, out, _ = self._run({
            "score": 78, "hard_conflicts": [{"type": "能力越界", "description": "提前使用锁定能力", "suggestion": ""}],
            "warnings": [], "suggestions": [],
        }, dict(CONFIRMATION_CONFIRM))
        self.assertFalse(out["passed"])
        db.close()

    def test_review_persisted_with_hard_conflicts(self):
        db, out, row = self._run({
            "score": 70, "hard_conflicts": [{"type": "人物", "description": "冲突", "suggestion": "改"}],
            "warnings": [], "suggestions": [],
        }, dict(CONFIRMATION_CONFIRM))
        stored = json.loads(row["issues"])
        self.assertEqual(stored["hard_conflicts"][0]["type"], "人物")
        self.assertFalse(stored["passed"])
        db.close()


if __name__ == "__main__":
    unittest.main()
