"""Prompt 契约结构测试（V2.7 策略2）。

只做结构兜底：断言 writer / outline / editor 三个模板中的关键纪律条款存在，
防止后续修改误删契约。不检查措辞细节（那是 prompt 迭代的自由空间），
也不触任何 LLM。
"""
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.base import PROMPTS_DIR


def _load(name: str) -> dict:
    return yaml.safe_load((PROMPTS_DIR / f"{name}.yaml").read_text(encoding="utf-8"))


class TestWriterContract(unittest.TestCase):
    def setUp(self):
        self.tpl = _load("writer")["system"]

    def test_pov_discipline_present(self):
        self.assertIn("视角纪律", self.tpl)
        self.assertIn("禁止全知旁白", self.tpl)

    def test_emotion_externalization_present(self):
        self.assertIn("情绪外化", self.tpl)

    def test_cliche_blacklist_present(self):
        self.assertIn("套话黑名单", self.tpl)
        self.assertIn("空气仿佛凝固了", self.tpl)
        self.assertIn("命运的齿轮", self.tpl)

    def test_time_expression_rule_present(self):
        # Ch7 时间漂移事故（"二十分钟" vs "明天午夜"）对应条款
        self.assertIn("时间表述规范", self.tpl)
        self.assertIn("二十分钟", self.tpl)

    def test_style_exemplar_present(self):
        self.assertIn("风格基准", self.tpl)
        self.assertIn("反例", self.tpl)
        self.assertIn("正例", self.tpl)

    def test_rewrite_system_keeps_discipline(self):
        tpl = _load("writer")["rewrite_system"]
        self.assertIn("套话黑名单", tpl)


class TestOutlineContract(unittest.TestCase):
    def test_card_boundary_rule_present(self):
        tpl = _load("outline")["system"]
        self.assertIn("契约边界", tpl)
        self.assertIn("只约定\"发生什么\"", tpl.replace("“", "\"").replace("”", "\""))

    def test_generation_keyword_untouched(self):
        # KeywordLLM 依赖 "生成 Chapter Card" 关键词路由，不得被改写
        user = _load("outline")["user"]
        self.assertIn("生成 Chapter Card", user)


class TestIdeaContract(unittest.TestCase):
    def test_blurb_field_and_spec_present(self):
        system = _load("idea")["system"]
        self.assertIn("简介写作规范", system)
        self.assertIn("120-250 字", system)
        self.assertIn("场景化悬念钩子", system)
        user = _load("idea")["user"]
        self.assertIn("blurb", user)

    def test_idea_keyword_untouched(self):
        # KeywordLLM 依赖 "候选选题" 关键词路由
        self.assertIn("候选选题", _load("idea")["user"])


class TestEditorContract(unittest.TestCase):
    def setUp(self):
        self.system = _load("editor")["system"]

    def test_style_diagnostic_fields_present(self):
        for field in ("immersion_score", "narration_density",
                      "cliche_hits", "pov_violations"):
            self.assertIn(field, self.system)

    def test_style_fields_are_diagnostic_only(self):
        self.assertIn("不单独决定", self.system)
        self.assertIn("rewrite_recommended", self.system)

    def test_review_keyword_untouched(self):
        # KeywordLLM 依赖 "审阅以下章节" 关键词路由
        self.assertIn("审阅以下章节", self.system)

    def test_time_expression_checklist_present(self):
        self.assertIn("时间表述", self.system)
        self.assertIn("单调向前", self.system)


if __name__ == "__main__":
    unittest.main()
