"""EditorAgent 篇幅判定与持久化测试（LLM 走 tests.fakes 替身，不消耗 API）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.editor_agent import EditorAgent
from core.story_bible import save_story_bible
from database.db import init_db
from tests.fakes import StaticLLM
from tests.fixtures import BIBLE, CARD


CONFIG = {"writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500}}


def make_chapter(db, content):
    cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
    book_id = cur.lastrowid
    save_story_bible(db, book_id, dict(BIBLE))
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, ?, 'DRAFT')",
        (book_id, json.dumps(CARD, ensure_ascii=False), content),
    )
    db.commit()
    return cur.lastrowid


class TestEditorAgent(unittest.TestCase):
    def _run(self, content):
        db = init_db(Path(tempfile.mkdtemp()) / "t.db")
        chapter_id = make_chapter(db, content)
        agent = EditorAgent(StaticLLM(), db, CONFIG)
        review = agent.run(chapter_id)
        row = db.execute(
            "SELECT * FROM reviews WHERE chapter_id = ?", (chapter_id,)
        ).fetchone()
        return db, review, row

    def test_under_target(self):
        db, review, _ = self._run("字" * 2000)
        self.assertEqual(review["word_count"], 2000)
        self.assertEqual(review["length_status"], "UNDER_TARGET")
        db.close()

    def test_normal(self):
        db, review, _ = self._run("字" * 3000)
        self.assertEqual(review["length_status"], "NORMAL")
        db.close()

    def test_over_target(self):
        db, review, _ = self._run("字" * 4000)
        self.assertEqual(review["length_status"], "OVER_TARGET")
        db.close()

    def test_length_verdict_falls_back_to_code_status(self):
        db, review, _ = self._run("字" * 3000)
        self.assertEqual(review["length_verdict"], "NORMAL")
        db.close()

    def test_word_count_ignores_whitespace(self):
        self.assertEqual(EditorAgent.count_words("a b\nc\t字"), 4)

    def test_review_persisted_with_word_count(self):
        db, review, row = self._run("字" * 2600)
        stored = json.loads(row["issues"])
        self.assertEqual(stored["word_count"], 2600)
        self.assertEqual(stored["length_status"], "NORMAL")
        self.assertEqual(row["agent"], "editor")
        self.assertIn("2600 字", row["summary"])
        db.close()


if __name__ == "__main__":
    unittest.main()
