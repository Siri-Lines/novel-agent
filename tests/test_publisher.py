"""Publisher 简介渲染测试（V2.8：blurb 字段 + 旧数据兜底）。

只测 _render_markdown 的纯渲染逻辑（dict 即可模拟行对象），零 LLM、零数据库。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.publisher_agent import PublisherAgent


BLURB = "入职殡仪馆的第一晚，法医陈默在冷藏柜第三格的尸体手里\n发现了一张字迹歪斜的纸条：\n\"凌晨两点后，不要数冷藏柜的数量。\"……"


def _book(idea_json: str) -> dict:
    return {"title": "测试书", "genre": "悬疑", "idea": idea_json, "story_bible": "{}"}


CHAPTER = {"title": "第一章", "chapter_no": 1, "content": "正文内容"}


class TestBlurbRendering(unittest.TestCase):
    def setUp(self):
        self.agent = PublisherAgent.__new__(PublisherAgent)  # 不走 __init__（无需 db/config）

    def _render(self, idea_json: str) -> str:
        return self.agent._render_markdown(_book(idea_json), [dict(CHAPTER)], [])

    def test_blurb_preferred_and_multiline_preserved(self):
        import json
        idea = json.dumps({"title": "测试书", "hook": "一句话简介", "blurb": BLURB},
                          ensure_ascii=False)
        md = self._render(idea)
        self.assertIn("## 简介", md)
        self.assertIn("入职殡仪馆的第一晚", md)
        self.assertIn("\n", md.split("## 简介", 1)[1])  # 换行保留
        self.assertNotIn("一句话简介", md)  # 有 blurb 时不再输出 hook

    def test_fallback_to_hook_when_no_blurb(self):
        import json
        idea = json.dumps({"title": "测试书", "hook": "一句话简介"}, ensure_ascii=False)
        md = self._render(idea)
        self.assertIn("一句话简介", md)  # 旧数据兜底

    def test_fallback_chain_to_title(self):
        import json
        md = self._render(json.dumps({"title": "测试书"}, ensure_ascii=False))
        # hook 与 blurb 均缺失时，简介回退到书名
        blurb_section = md.split("## 简介", 1)[1].split("## 目录", 1)[0]
        self.assertIn("测试书", blurb_section)


if __name__ == "__main__":
    unittest.main()
