"""Story Bible 存取与校验测试。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.story_bible import (
    load_story_bible,
    normalize_bible,
    save_story_bible,
    validate_story_bible,
)
from database.db import init_db
from tests.fixtures import BIBLE


def make_db():
    tmp = tempfile.mkdtemp()
    db = init_db(Path(tmp) / "t.db")
    cur = db.execute("INSERT INTO books (title, idea) VALUES ('测试', '{}')")
    db.commit()
    return db, cur.lastrowid


class TestStoryBible(unittest.TestCase):
    def setUp(self):
        self.db, self.book_id = make_db()

    def tearDown(self):
        self.db.close()

    def test_roundtrip(self):
        saved = save_story_bible(self.db, self.book_id, dict(BIBLE))
        loaded = load_story_bible(self.db, self.book_id)
        self.assertEqual(saved, loaded)
        self.assertEqual(loaded["characters"][0]["name"], "张三")

    def test_missing_sections_raise(self):
        bad = {k: v for k, v in BIBLE.items() if k != "world"}
        with self.assertRaises(ValueError) as cm:
            save_story_bible(self.db, self.book_id, bad)
        self.assertIn("world", str(cm.exception))

    def test_load_without_bible_raises(self):
        with self.assertRaises(ValueError):
            load_story_bible(self.db, self.book_id)

    def test_validate_full_bible_passes(self):
        self.assertEqual(validate_story_bible(dict(BIBLE)), [])

    def test_normalize_wraps_strings_and_none(self):
        raw = dict(BIBLE, characters="张三", power_system=None, forbidden_facts=None)
        norm = normalize_bible(raw)
        self.assertEqual(norm["characters"], ["张三"])
        self.assertEqual(norm["power_system"], "")
        self.assertEqual(norm["forbidden_facts"], [])


if __name__ == "__main__":
    unittest.main()
