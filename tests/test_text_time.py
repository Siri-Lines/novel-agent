"""V2.8 P1b 正文时间表述提取与章卡坐标比对测试（零 LLM 计算 + Editor 接入）。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.text_time import check_text_time, extract_time_expressions, parse_cn_number
from database.db import init_db
from tests.fakes import KeywordLLM
from tests.fixtures import CARD


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


class TestParseCnNumber(unittest.TestCase):
    def test_arabic(self):
        self.assertEqual(parse_cn_number("23"), 23.0)
        self.assertEqual(parse_cn_number("2.5"), 2.5)

    def test_chinese(self):
        self.assertEqual(parse_cn_number("一"), 1)
        self.assertEqual(parse_cn_number("两"), 2)
        self.assertEqual(parse_cn_number("十"), 10)
        self.assertEqual(parse_cn_number("二十"), 20)
        self.assertEqual(parse_cn_number("二十三"), 23)
        self.assertEqual(parse_cn_number("一百零五"), 105)

    def test_invalid(self):
        self.assertIsNone(parse_cn_number("某"))


class TestExtractTimeExpressions(unittest.TestCase):
    def test_durations_mixed_units(self):
        text = "等了二十分钟。三个小时后他醒了。第二天清晨，过了两天才回来。"
        stats = extract_time_expressions(text)
        hours = sorted(d["hours"] for d in stats["durations"])
        self.assertAlmostEqual(hours[0], 20 / 60, places=3)  # 二十分钟
        self.assertAlmostEqual(hours[1], 3.0, places=3)       # 三个小时
        self.assertAlmostEqual(hours[2], 48.0, places=3)      # 两天
        self.assertEqual(stats["max_duration_hours"], 48.0)

    def test_half_hour(self):
        stats = extract_time_expressions("一个半小时过去了")
        self.assertAlmostEqual(stats["max_duration_hours"], 1.5, places=3)

    def test_day_jumps(self):
        stats = extract_time_expressions("先是忙到深夜。次日他去了码头。三天后才知道结果。")
        self.assertEqual(stats["day_jump_count"], 2)  # 次日 + 三天后
        self.assertIn("次日", stats["day_jump_samples"][0])

    def test_plain_text_no_expressions(self):
        stats = extract_time_expressions("他推门进去，屋里没人。")
        self.assertEqual(stats["durations"], [])
        self.assertEqual(stats["day_jump_count"], 0)
        self.assertEqual(stats["max_duration_hours"], 0.0)


class TestCheckTextTime(unittest.TestCase):
    def test_clean_content_passes(self):
        card = {"duration_hours": 6}
        result = check_text_time("他等了半小时，然后动手。", card)
        self.assertTrue(result["passed"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["max_duration_hours"], 0.5)

    def test_duration_exceeds_card(self):
        # Ch9 型：正文"六个小时"超过章卡 span 2.5
        card = {"duration_hours": 2.5}
        result = check_text_time("接下来的六个小时里，他把整栋楼翻了一遍。", card)
        self.assertFalse(result["passed"])
        self.assertEqual(result["findings"][0]["check"], "duration_exceeds_card")
        self.assertIn("六个小时", result["findings"][0]["evidence"])

    def test_day_jump_exceeds_card(self):
        card = {"duration_hours": 2.5}
        result = check_text_time("当晚收工。第二天他去认了尸。", card)
        self.assertFalse(result["passed"])
        self.assertEqual(result["findings"][0]["check"], "day_jump_exceeds_card")

    def test_day_jump_within_span_ok(self):
        card = {"duration_hours": 72}
        result = check_text_time("第二天他去认了尸。", card)
        self.assertTrue(result["passed"])

    def test_old_card_skipped(self):
        result = check_text_time("第二天。", {})
        self.assertTrue(result["skipped"])
        result2 = check_text_time("第二天。", {"duration_hours": None})
        self.assertTrue(result2["skipped"])

    def test_non_numeric_duration_skipped(self):
        result = check_text_time("第二天。", {"duration_hours": "约两小时"})
        self.assertTrue(result["skipped"])


class TestEditorWiring(unittest.TestCase):
    """EditorAgent.run 接入：留痕 + problems 注入（不触发 need_rewrite）。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        cur = self.db.execute(
            "INSERT INTO books (title, status) VALUES ('t', 'WRITING')")
        self.book_id = cur.lastrowid
        from core.story_bible import save_story_bible
        from tests.fixtures import BIBLE
        save_story_bible(self.db, self.book_id, dict(BIBLE))
        cur = self.db.execute(
            "INSERT INTO chapters (book_id, chapter_no, title, chapter_card, content, status) "
            "VALUES (?, 1, 'c', ?, ?, 'DRAFT')",
            (self.book_id,
             __import__("json").dumps({**CARD, "duration_hours": 2.5}, ensure_ascii=False),
             "他等了二十分钟。接下来的六个小时里，楼被翻遍了。"),
        )
        self.db.commit()
        self.chapter_id = cur.lastrowid

    def tearDown(self):
        self.db.close()

    def _editor(self):
        from agents.editor_agent import EditorAgent
        llm = KeywordLLM(json_responses={
            "审阅以下章节": {
                "hook_score": 80, "commercial_score": 80, "power_system_score": 80,
                "information_density_score": 80, "ai_flavor_score": 80,
                "protagonist_agency_score": 80, "next_chapter_pull_score": 80,
                "overall_score": 80, "problems": [], "revision_suggestions": [],
                "length_verdict": "NORMAL",
            },
        })
        return EditorAgent(llm, self.db, {"writing": {"min_words": 1, "max_words": 99999}})

    def test_findings_recorded_and_injected(self):
        review = self._editor().run(self.chapter_id)
        check = review["time_expression_check"]
        self.assertFalse(check["passed"])
        self.assertEqual(check["findings"][0]["check"], "duration_exceeds_card")
        # findings 注入 problems，供定点重写看见
        self.assertTrue(any("[时间表述]" in p for p in review["problems"]))
        # 但不触发 need_rewrite（problems 不在硬触发清单内）
        from core.pipeline import need_rewrite
        self.assertFalse(need_rewrite(review))

    def test_clean_content_no_injection(self):
        self.db.execute(
            "UPDATE chapters SET content = ? WHERE id = ?",
            ("他推门进去，屋里没人，桌上落着灰。", self.chapter_id),
        )
        self.db.commit()
        review = self._editor().run(self.chapter_id)
        self.assertTrue(review["time_expression_check"]["passed"])
        self.assertEqual(review["problems"], [])


if __name__ == "__main__":
    unittest.main()
