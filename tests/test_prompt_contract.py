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

    def test_psych_presence_present(self):
        # V2.9 反"文字冰冷"：心理在场为双要求之一，凑字数禁令不得误伤心理活动
        self.assertIn("心理在场", self.tpl)
        self.assertIn("内心冲突", self.tpl)
        self.assertIn("即时心理反应", self.tpl)
        self.assertIn("心理活动不是凑字数", self.tpl)

    def test_horror_atmosphere_rule_present(self):
        # V2.9 题材氛围条款：具体感官 + 心理承受过程，禁形容词堆砌
        self.assertIn("恐怖氛围营造", self.tpl)
        self.assertIn("心理承受过程", self.tpl)

    def test_style_exemplar_covers_psych(self):
        self.assertIn("风格基准", self.tpl)
        self.assertIn("反例", self.tpl)
        self.assertIn("正例", self.tpl)
        # 心理在场正例必须存在（纯流程反例 + 动作与心理咬合正例）
        self.assertIn("只有动作没有内心", self.tpl)
        self.assertIn("比思考先到", self.tpl)

    def test_decision_motivation_present(self):
        # 心理在场第 d 类：关键行动必须交代即时判断与"为什么这样做"，
        # 禁止动机悬空的动作戏；风格基准须有对应反例/正例
        self.assertIn("决策判断与动机", self.tpl)
        self.assertIn("动机悬空", self.tpl)
        self.assertIn("此刻在想什么", self.tpl)
        self.assertIn("决策可溯因", self.tpl)
        # 与动作对话穿插、禁止大段静态独白的约束必须同时在场
        self.assertIn("大段静态独白", self.tpl)

    def test_split_revision_contract_present(self):
        # V2.10 拆章契约：专用模板存在，分界标记与"只拆不改"铁律在场
        tpl = _load("writer")
        split_system = tpl.get("split_system") or ""
        self.assertTrue(split_system, "writer.yaml 缺少 split_system 模板")
        self.assertIn("---SPLIT---", split_system)
        self.assertIn("只拆不改", split_system)
        self.assertIn("自然断点", split_system)
        self.assertIn("前情回顾", split_system)
        self.assertIn("心理", split_system)  # 拆分不得产生心理空窗
        self.assertTrue(tpl.get("split_user"), "writer.yaml 缺少 split_user 模板")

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
                      "cliche_hits", "pov_violations", "psych_depth"):
            self.assertIn(field, self.system)

    def test_immersion_definition_covers_psych_absence(self):
        # V2.9：沉浸感定义必须同时检测"流程文"（只有外化、没有内心）
        self.assertIn("流程文", self.system)

    def test_psych_depth_definition_covers_decision_motivation(self):
        # psych_depth 评审维度必须覆盖第四类心理活动（决策判断与动机），
        # 并将"动机悬空的动作戏"计入缺失
        self.assertIn("决策判断与动机", self.system)
        self.assertIn("动机悬空", self.system)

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
