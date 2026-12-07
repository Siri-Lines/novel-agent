"""测试共用 LLM 替身与预置评审。

所有测试文件从这里导入，禁止在测试文件里自行定义 FakeLLM 类。
四种替身覆盖全部测试场景，行为与历史上的分散实现完全一致。
"""


class KeywordLLM:
    """按 prompt 关键词返回预置结果的 LLM 替身。

    无关键词匹配时抛 AssertionError（fail fast，防止测试静默走过错误分支）。
    """

    def __init__(self, json_responses=None, text_response="# 第一章\n测试正文"):
        self.json_responses = json_responses or {}
        self.text_response = text_response
        self.last_prompt = ""  # 最近一次 chat_json 的完整 prompt（断言注入内容时用）

    def chat_json(self, messages, **kwargs):
        text = " ".join(str(m["content"]) for m in messages)
        self.last_prompt = text
        for keyword, obj in self.json_responses.items():
            if keyword in text:
                return obj
        raise AssertionError(f"没有匹配的预置响应: {text[:120]}")

    def chat(self, messages, **kwargs):
        return self.text_response


class StaticLLM:
    """所有调用返回同一结果的 LLM 替身（测试 Agent 内部逻辑时用）。"""

    def __init__(self, result=None):
        self.result = result if result is not None else {}

    def chat_json(self, messages, **kwargs):
        return dict(self.result)

    def chat(self, messages, **kwargs):
        return ""


class ScriptedLLM:
    """按调用顺序返回预置结果的 LLM 替身（测试多步流程时用）。"""

    def __init__(self, json_responses=None, chat_responses=None):
        self.json_queue = list(json_responses or [])
        self.chat_queue = list(chat_responses or [])

    def chat_json(self, messages, **kwargs):
        assert self.json_queue, "chat_json 调用次数超出预置响应"
        return self.json_queue.pop(0)

    def chat(self, messages, **kwargs):
        assert self.chat_queue, "chat 调用次数超出预置响应"
        return self.chat_queue.pop(0)


class RecordingLLM:
    """ScriptedLLM + 记录每次调用的完整消息文本（断言 Prompt 注入内容时用）。"""

    def __init__(self, json_responses=None, chat_responses=None):
        self.json_queue = list(json_responses or [])
        self.chat_queue = list(chat_responses or [])
        self.json_prompts = []
        self.chat_prompts = []

    def chat_json(self, messages, **kwargs):
        self.json_prompts.append(" ".join(str(m["content"]) for m in messages))
        assert self.json_queue, "chat_json 调用次数超出预置响应"
        return self.json_queue.pop(0)

    def chat(self, messages, **kwargs):
        self.chat_prompts.append(" ".join(str(m["content"]) for m in messages))
        assert self.chat_queue, "chat 调用次数超出预置响应"
        return self.chat_queue.pop(0)


GOOD_REVIEW = {
    "hook_score": 82, "commercial_score": 78, "power_system_score": 85,
    "information_density_score": 72, "ai_flavor_score": 68,
    "protagonist_agency_score": 80, "next_chapter_pull_score": 75,
    "overall_score": 77, "information_overload": False, "overloaded_elements": [],
    "overload_suggestion": "", "abrupt_mystery_terms": [], "abrupt_terms_severity": "none",
    "core_event": "事件", "core_flaw": "", "rewrite_recommended": False,
    "next_chapter_pull": "问题", "length_verdict": "NORMAL",
    "problems": [], "revision_suggestions": [],
}

BAD_REVIEW = {
    **GOOD_REVIEW,
    "hook_score": 55, "overall_score": 70,
    "problems": ["开头拖沓"], "revision_suggestions": ["压缩开篇"],
}
