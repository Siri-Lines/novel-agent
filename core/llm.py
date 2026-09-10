"""统一 LLM 调用封装（OpenAI 兼容 API）。

所有 Agent 必须通过 LLMClient 调用模型，禁止自行创建客户端或散落调用。
切换服务商/模型只需改 .env（OPENAI_BASE_URL / LLM_MODEL）。

网络重试：仅对临时网络错误（连接失败/超时/限流/5xx）做有限次重试，
指数退避；模型逻辑错误（4xx 等）立即抛出，绝不重试。
"""
import json
import os
import time

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

from .config import get_config

RETRYABLE_EXCEPTIONS = (
    APIConnectionError,       # 含 APITimeoutError（其子类）：连接失败/超时
    InternalServerError,      # 500
    RateLimitError,           # 429 限流
)


def _extract_json(text: str) -> str:
    """剥离模型偶尔包裹的 markdown 代码块。"""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    return text.strip()


class LLMClient:
    def __init__(self, config: dict | None = None):
        cfg = config or get_config()
        llm_cfg = cfg.get("llm", {})
        self.model = os.getenv("LLM_MODEL") or llm_cfg.get("model")
        self.temperature = llm_cfg.get("temperature", 0.7)
        self.max_tokens = llm_cfg.get("max_tokens", 4096)
        self.max_retries = int(llm_cfg.get("max_retries", 2))
        self.retry_base_delay = float(llm_cfg.get("retry_base_delay", 2.0))
        if not self.model:
            raise ValueError(
                "未配置模型：请在 .env 设置 LLM_MODEL，或在 config.yaml 填写 llm.model"
            )
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError(
                "未配置 OPENAI_API_KEY：请复制 .env.example 为 .env 并填入密钥"
            )
        self._client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL"),
            timeout=llm_cfg.get("timeout", 120),
        )
        self.call_count = 0  # 本次会话的 LLM 调用计数（成本观测，按逻辑调用计）
        self.retry_count = 0  # 本次会话的网络重试计数（最终报告统计用）

    def chat(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        self.call_count += 1
        kwargs = dict(
            model=self.model,
            messages=messages,
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        last_exc = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._client.chat.completions.create(**kwargs)
                return resp.choices[0].message.content or ""
            except RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break  # 达到上限：抛出原始错误
                self.retry_count += 1
                time.sleep(self.retry_base_delay * (2 ** attempt))  # 指数退避
        raise last_exc

    def chat_json(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict:
        """要求模型返回 JSON 并解析（结构化输出统一入口）。

        输出被 max_tokens 截断导致 JSON 解析失败时，以 4 倍上限重试一次
        （截断是可恢复的输出问题，不是模型逻辑错误；只重试一次，不无限循环）。
        """
        text = self.chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=True)
        try:
            return json.loads(_extract_json(text))
        except json.JSONDecodeError:
            if max_tokens is None or max_tokens <= 0:
                max_tokens = self.max_tokens
            self.retry_count += 1
            bigger = min(max_tokens * 4, 16384)
            text = self.chat(messages, temperature=temperature, max_tokens=bigger, json_mode=True)
            return json.loads(_extract_json(text))
