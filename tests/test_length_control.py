"""V2.8 P2a/P2b 定向治理 pass 测试：篇幅压缩 + 文风重写（LLM 全部走替身，不消耗 API）。

触发条件均为确定性字段（word_count 算术 / cliche_hits 计数 / 密度+沉浸感组合），
不依赖 Editor 的主观 verdict；变差即回退，不占 MAX_REWRITES 常规预算。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.pipeline import Pipeline, PipelineRunner, Stage
from database.db import init_db
from tests.fakes import BAD_REVIEW, GOOD_REVIEW, RecordingLLM, ScriptedLLM, StaticLLM
from tests.fixtures import BIBLE, CARD, COMPLIANCE_OK


def make_db():
    tmp = tempfile.mkdtemp()
    return init_db(Path(tmp) / "t.db"), tmp


def setup_chapter(db, content="# 初稿正文", card=None):
    """直接构造处于 WRITING 阶段、已有初稿的 book + chapter。"""
    cur = db.execute(
        "INSERT INTO books (title, idea, story_bible, status) VALUES ('测试', '{}', ?, 'WRITING')",
        (json.dumps(BIBLE, ensure_ascii=False),),
    )
    book_id = cur.lastrowid
    cur = db.execute(
        "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, content, status) "
        "VALUES (?, 1, 1, '第一章', ?, ?, 'DRAFT')",
        (book_id, json.dumps(card or CARD, ensure_ascii=False), content),
    )
    db.commit()
    return book_id, cur.lastrowid


CONFIG = {
    "output": {"novels_dir": str(Path(tempfile.mkdtemp()) / "out")},
    "pipeline": {"allow_fallback": True},
    "writing": {"target_words": 3000, "min_words": 2500, "max_words": 3500,
                "hard_over_ratio": 1.15},
    "style": {"max_cliche_hits": 3, "high_density_immersion_floor": 60},
}

CLICHES = ["嘴角勾起一抹弧度", "眼底闪过一丝精光", "空气仿佛凝固了"]


class TestPlans(unittest.TestCase):
    """触发判定：纯算术 / 纯计数，零 LLM。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.runner = PipelineRunner(self.db, StaticLLM(), CONFIG)

    def tearDown(self):
        self.db.close()

    def test_compress_over_ratio_triggers(self):
        plan = self.runner._compress_plan({}, {"word_count": 4200})  # 4200 > 3500*1.15
        self.assertIsNotNone(plan)
        self.assertIn("篇幅硬约束", plan["problems"][0])

    def test_compress_within_ratio_not_triggers(self):
        self.assertIsNone(self.runner._compress_plan({}, {"word_count": 4000}))
        self.assertIsNone(self.runner._compress_plan({}, {"word_count": 3500}))

    def test_compress_card_max_words_priority(self):
        # 章卡 max_words=2000 优先于 config 3500：2500 字即超硬阈值 2300
        plan = self.runner._compress_plan({"max_words": 2000}, {"word_count": 2500})
        self.assertIsNotNone(plan)
        self.assertIn("2000", plan["problems"][0])

    def test_compress_bad_word_count_not_crash(self):
        self.assertIsNone(self.runner._compress_plan({}, {"word_count": "很多"}))
        self.assertIsNone(self.runner._compress_plan({}, {}))

    def test_style_cliche_threshold(self):
        self.assertIsNotNone(self.runner._style_plan({"cliche_hits": CLICHES}))
        self.assertIsNone(self.runner._style_plan({"cliche_hits": CLICHES[:2]}))

    def test_style_high_density_low_immersion(self):
        review = {"narration_density": "high", "immersion_score": 50}
        plan = self.runner._style_plan(review)
        self.assertIsNotNone(plan)
        self.assertIn("叙述密度", plan["problems"][0])

    def test_style_high_density_missing_immersion_not_triggers(self):
        # Editor 未输出 immersion_score → 不构成触发信号（保守）
        self.assertIsNone(self.runner._style_plan({"narration_density": "high"}))
        self.assertIsNone(
            self.runner._style_plan({"narration_density": "high", "immersion_score": None}))

    def test_style_high_density_good_immersion_not_triggers(self):
        review = {"narration_density": "high", "immersion_score": 75}
        self.assertIsNone(self.runner._style_plan(review))

    def test_style_psych_low_triggers(self):
        # V2.9：心理在场缺失（文字冰冷）→ 文风治理触发
        plan = self.runner._style_plan({"psych_depth": "low"})
        self.assertIsNotNone(plan)
        self.assertIn("心理在场不足", plan["problems"][0])

    def test_style_psych_medium_or_missing_not_triggers(self):
        # medium/high 不触发；Editor 未输出（旧评审兼容）不触发
        self.assertIsNone(self.runner._style_plan({"psych_depth": "medium"}))
        self.assertIsNone(self.runner._style_plan({"psych_depth": "high"}))
        self.assertIsNone(self.runner._style_plan({"psych_depth": None}))
        self.assertIsNone(self.runner._style_plan({}))

    def test_compress_plan_protects_psych(self):
        # V2.9：压缩建议必须显式保护心理节拍，防止压缩 pass 砍掉温度
        plan = self.runner._compress_plan({}, {"word_count": 4200})
        self.assertIn("心理", plan["revision_suggestions"][0])


class TestCompressPass(unittest.TestCase):
    """P2a 篇幅硬约束：超 max_words×ratio → 一次定向压缩。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_chapter(self.db, content="水" * 4200)

    def tearDown(self):
        self.db.close()

    def _run(self, llm):
        return PipelineRunner(self.db, llm, CONFIG).edit_chapter(self.chapter_id)

    def _content(self):
        return self.db.execute(
            "SELECT content FROM chapters WHERE id = ?", (self.chapter_id,)
        ).fetchone()["content"]

    def test_over_ratio_triggers_one_compress(self):
        llm = RecordingLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 压缩稿"],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["compress_1"])
        self.assertEqual(result["final_version"], "compress_1")
        self.assertEqual(result["rewrite_count"], 1)
        self.assertEqual(self._content(), "# 压缩稿")
        # 定向压缩指令已注入 Writer 重写 prompt，且携带具体字数
        self.assertIn("篇幅硬约束", llm.chat_prompts[0])
        self.assertIn("4200", llm.chat_prompts[0])
        self.assertIn("3500", llm.chat_prompts[0])
        self.assertEqual(Pipeline(self.db).current_stage(self.book_id), Stage.EDITING)

    def test_within_ratio_no_pass(self):
        # 3600 字超上限 3500 但低于硬阈值 4025：自然超出，不触发定向压缩
        self.db.execute(
            "UPDATE chapters SET content = ? WHERE id = ?", ("水" * 3600, self.chapter_id)
        )
        self.db.commit()
        llm = ScriptedLLM(json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW)])
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], [])
        self.assertEqual(result["rewrite_count"], 0)
        self.assertEqual(result["final_version"], "original")

    def test_card_max_words_overrides_config(self):
        # 章卡收紧到 2000：2500 字（config 视角正常）也触发压缩
        self.db.execute(
            "UPDATE chapters SET content = ?, chapter_card = ? WHERE id = ?",
            ("水" * 2500, json.dumps({**CARD, "max_words": 2000}, ensure_ascii=False),
             self.chapter_id),
        )
        self.db.commit()
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 压缩稿"],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["compress_1"])
        self.assertEqual(result["final_version"], "compress_1")

    def test_worse_compress_rolls_back(self):
        worse = {**GOOD_REVIEW, "overall_score": 60}
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW), worse],
            chat_responses=["# 压缩稿", "水" * 4200],  # 第二次 chat：压缩回退后拆章跟进尝试（无标记→校验失败→再回退）
        )
        result = self._run(llm)
        # 压缩变差：保留初稿
        self.assertEqual(result["final_version"], "original")
        self.assertEqual(self._content(), "水" * 4200)
        self.assertEqual(result["rewrite_count"], 1)  # 重写发生过，但被否决
        self.assertEqual(result["targeted_passes"], ["compress_1", "split_1"])
        self.assertIsNone(result["split_extra_chapter"])


class TestStylePass(unittest.TestCase):
    """P2b 文风治理：文风诊断超标 → 一次定向文风重写。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_chapter(self.db)

    def tearDown(self):
        self.db.close()

    def _run(self, llm):
        return PipelineRunner(self.db, llm, CONFIG).edit_chapter(self.chapter_id)

    def _content(self):
        return self.db.execute(
            "SELECT content FROM chapters WHERE id = ?", (self.chapter_id,)
        ).fetchone()["content"]

    def test_cliche_hits_triggers_style_pass(self):
        clichy = {**GOOD_REVIEW, "cliche_hits": CLICHES}
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), clichy, dict(GOOD_REVIEW)],
            chat_responses=["# 文风稿"],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["style_1"])
        self.assertEqual(result["final_version"], "style_1")
        self.assertEqual(self._content(), "# 文风稿")

    def test_high_density_low_immersion_triggers(self):
        dense = {**GOOD_REVIEW, "narration_density": "high", "immersion_score": 50}
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dense, dict(GOOD_REVIEW)],
            chat_responses=["# 文风稿"],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["style_1"])

    def test_below_threshold_no_pass(self):
        mild = {**GOOD_REVIEW, "cliche_hits": CLICHES[:2]}
        llm = ScriptedLLM(json_responses=[dict(COMPLIANCE_OK), mild])
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], [])
        self.assertEqual(result["rewrite_count"], 0)

    def test_style_worse_rolls_back(self):
        clichy = {**GOOD_REVIEW, "cliche_hits": CLICHES}
        worse = {**GOOD_REVIEW, "overall_score": 60}
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), clichy, worse],
            chat_responses=["# 文风稿"],
        )
        result = self._run(llm)
        self.assertEqual(result["final_version"], "original")
        self.assertEqual(self._content(), "# 初稿正文")


class TestPassInterplay(unittest.TestCase):
    """定向 pass 与常规重写预算的关系。"""

    def setUp(self):
        self.db, self.tmp = make_db()

    def tearDown(self):
        self.db.close()

    def _content(self, chapter_id):
        return self.db.execute(
            "SELECT content FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()["content"]

    def test_both_passes_run_sequentially(self):
        """篇幅 + 文风双触发：压缩采纳后，文风重写以压缩稿为基线。"""
        _, chapter_id = setup_chapter(self.db, content="水" * 4200)
        clichy = {**GOOD_REVIEW, "cliche_hits": CLICHES}
        llm = RecordingLLM(
            json_responses=[dict(COMPLIANCE_OK), clichy, clichy, dict(GOOD_REVIEW)],
            chat_responses=["# 压缩稿", "# 文风稿"],
        )
        result = PipelineRunner(self.db, llm, CONFIG).edit_chapter(chapter_id)
        self.assertEqual(result["targeted_passes"], ["compress_1", "style_1"])
        self.assertEqual(result["final_version"], "style_1")
        self.assertEqual(self._content(chapter_id), "# 文风稿")
        # 文风重写的 original_chapter 是已采纳的压缩稿（writer.rewrite 读库内正文）
        self.assertIn("# 压缩稿", llm.chat_prompts[1])

    def test_targeted_pass_does_not_consume_regular_budget(self):
        """压缩 pass 后常规重写仍可用满 MAX_REWRITES=2 次。"""
        _, chapter_id = setup_chapter(self.db, content="水" * 4200)
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(BAD_REVIEW), dict(BAD_REVIEW),
                            dict(BAD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 压缩稿", "# 重写1", "# 重写2"],
        )
        result = PipelineRunner(self.db, llm, CONFIG).edit_chapter(chapter_id)
        # compress_1 + rewrite_1 + rewrite_2，常规预算未被打折
        self.assertEqual(result["final_version"], "rewrite_2")
        self.assertEqual(result["rewrite_count"], 3)
        self.assertEqual(self._content(chapter_id), "# 重写2")
        self.assertEqual(len(llm.chat_queue), 0)

    def test_passes_persisted_as_versions(self):
        """定向 pass 的评审同样落 reviews 表，版本可追溯。"""
        _, chapter_id = setup_chapter(self.db, content="水" * 4200)
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["# 压缩稿"],
        )
        PipelineRunner(self.db, llm, CONFIG).edit_chapter(chapter_id)
        rows = self.db.execute(
            "SELECT issues FROM reviews WHERE chapter_id = ? AND agent = 'editor' ORDER BY id",
            (chapter_id,),
        ).fetchall()
        versions = [json.loads(r["issues"]).get("version") for r in rows]
        self.assertEqual(versions, ["original", "compress_1"])


class TestSplitPlan(unittest.TestCase):
    """V2.10 拆章触发判定：纯算术，零 LLM。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.runner = PipelineRunner(self.db, StaticLLM(), CONFIG)

    def tearDown(self):
        self.db.close()

    def test_still_over_hard_limit_triggers(self):
        plan = self.runner._split_plan({}, {"word_count": 4200})  # 4200 > 3500*1.15
        self.assertIsNotNone(plan)
        self.assertIn("篇幅拆章", plan["problems"][0])
        self.assertIn("（上）（下）", plan["revision_suggestions"][0])

    def test_within_hard_limit_not_triggers(self):
        self.assertIsNone(self.runner._split_plan({}, {"word_count": 4000}))
        self.assertIsNone(self.runner._split_plan({}, {"word_count": 3500}))
        self.assertIsNone(self.runner._split_plan({}, {}))

    def test_card_max_words_priority(self):
        plan = self.runner._split_plan({"max_words": 2000}, {"word_count": 2500})
        self.assertIsNotNone(plan)
        self.assertIn("2000", plan["problems"][0])

    def test_disabled_by_config(self):
        cfg = {**CONFIG, "writing": {**CONFIG["writing"], "split_on_over": False}}
        runner = PipelineRunner(self.db, StaticLLM(), cfg)
        self.assertIsNone(runner._split_plan({}, {"word_count": 4200}))

    def test_split_parts_valid(self):
        parts = self.runner._split_parts(
            "上" * 2100 + "\n\n---SPLIT---\n\n" + "下" * 2100, {})
        self.assertIsNotNone(parts)
        a, b = parts
        self.assertEqual(a, "上" * 2100)
        self.assertEqual(b, "下" * 2100)

    def test_split_parts_rejects_missing_marker(self):
        self.assertIsNone(self.runner._split_parts("上半章\n下半章", {}))

    def test_split_parts_rejects_two_markers(self):
        text = "上\n\n---SPLIT---\n\n中\n\n---SPLIT---\n\n下"
        self.assertIsNone(self.runner._split_parts(text, {}))

    def test_split_parts_rejects_side_over_limit(self):
        # 一侧 4200 字仍超硬上限 4025 → 拆了等于没拆
        text = "上" * 4200 + "\n\n---SPLIT---\n\n" + "下" * 100
        self.assertIsNone(self.runner._split_parts(text, {}))

    def test_split_parts_rejects_imbalance(self):
        # 两侧失衡：少的一侧不足多的一半 → 拆分无意义
        text = "上" * 3000 + "\n\n---SPLIT---\n\n" + "下" * 1000
        self.assertIsNone(self.runner._split_parts(text, {}))


class TestSplitPass(unittest.TestCase):
    """V2.10 拆章 pass：压缩后仍超硬上限 → 拆为（上）（下）两行落库。"""

    def setUp(self):
        self.db, self.tmp = make_db()
        self.book_id, self.chapter_id = setup_chapter(self.db, content="水" * 4200)

    def tearDown(self):
        self.db.close()

    def _run(self, llm):
        return PipelineRunner(self.db, llm, CONFIG).edit_chapter(self.chapter_id)

    def _chapters(self):
        return self.db.execute(
            "SELECT chapter_no, title, content FROM chapters "
            "WHERE book_id = ? ORDER BY chapter_no", (self.book_id,)
        ).fetchall()

    def test_split_after_compress_still_over(self):
        # 压缩稿仍 4200 字 → 拆章触发，落库为两行
        split_text = "上" * 2100 + "\n\n---SPLIT---\n\n" + "下" * 2100
        llm = RecordingLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["水" * 4200, split_text],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["compress_1", "split_1"])
        self.assertEqual(result["final_version"], "split_1")
        self.assertIsNotNone(result["split_extra_chapter"])
        rows = self._chapters()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["chapter_no"], 1)
        self.assertEqual(rows[0]["title"], "第一章（上）")
        self.assertEqual(rows[0]["content"], "上" * 2100)
        self.assertEqual(rows[1]["chapter_no"], 2)
        self.assertEqual(rows[1]["title"], "第一章（下）")
        self.assertEqual(rows[1]["content"], "下" * 2100)
        self.assertEqual(Pipeline(self.db).current_stage(self.book_id), Stage.EDITING)
        # 拆章指令已注入 Writer split prompt
        self.assertIn("篇幅拆章", llm.chat_prompts[1])

    def test_split_invalid_marker_rolls_back(self):
        # 分界标记无效 → 整体回退，保留压缩稿，不新增章节行
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["水" * 4200, "# 没有分界标记的稿件"],
        )
        result = self._run(llm)
        self.assertEqual(result["targeted_passes"], ["compress_1", "split_1"])
        self.assertEqual(result["final_version"], "compress_1")
        self.assertIsNone(result["split_extra_chapter"])
        rows = self._chapters()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content"], "水" * 4200)

    def test_split_worse_rolls_back(self):
        # 拆分复审变差 → 保留压缩稿
        worse = {**GOOD_REVIEW, "overall_score": 60}
        split_text = "上" * 2100 + "\n\n---SPLIT---\n\n" + "下" * 2100
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(GOOD_REVIEW), worse],
            chat_responses=["水" * 4200, split_text],
        )
        result = self._run(llm)
        self.assertEqual(result["final_version"], "compress_1")
        rows = self._chapters()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content"], "水" * 4200)

    def test_split_shifts_later_chapter_numbers(self):
        # 中段章节拆分：后续章号整体 +1，不产生章号冲突
        cur = self.db.execute(
            "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, "
            "content, status) VALUES (?, 1, 2, '第二章', ?, '后文', 'DRAFT')",
            (self.book_id, json.dumps(CARD, ensure_ascii=False)),
        )
        self.db.commit()
        cur.lastrowid  # 占位第 2 章
        split_text = "上" * 2100 + "\n\n---SPLIT---\n\n" + "下" * 2100
        llm = ScriptedLLM(
            json_responses=[dict(COMPLIANCE_OK), dict(GOOD_REVIEW),
                            dict(GOOD_REVIEW), dict(GOOD_REVIEW)],
            chat_responses=["水" * 4200, split_text],
        )
        result = self._run(llm)
        self.assertEqual(result["final_version"], "split_1")
        rows = self._chapters()
        self.assertEqual(
            [(r["chapter_no"], r["title"]) for r in rows],
            [(1, "第一章（上）"), (2, "第一章（下）"), (3, "第二章")],
        )


if __name__ == "__main__":
    unittest.main()
