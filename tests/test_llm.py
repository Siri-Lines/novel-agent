"""LLMClient 单元测试（mock，不消耗真实 API）。"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import openai

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import llm as llm_module
from core.llm import LLMClient, _extract_json

LLM_CONFIG = {"llm": {"temperature": 0.7, "max_tokens": 100, "timeout": 10,
                      "max_retries": 2, "retry_base_delay": 0.01}}
ENV = {
    "LLM_MODEL": "test-model",
    "OPENAI_API_KEY": "sk-test",
    "OPENAI_BASE_URL": "https://example.com/v1",
}


def fake_openai_client(text: str):
    message = mock.Mock(content=text)
    completion = mock.Mock(choices=[mock.Mock(message=message)])
    client = mock.Mock()
    client.chat.completions.create.return_value = completion
    return client


def conn_error():
    return openai.APIConnectionError(message="connection failed", request=None)


def bad_request():
    return openai.BadRequestError("invalid prompt", response=mock.Mock(), body=None)


class TestLLMClient(unittest.TestCase):
    def setUp(self):
        self.env_patch = mock.patch.dict(os.environ, ENV, clear=False)
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()

    def _client(self, text):
        fake = fake_openai_client(text)
        with mock.patch.object(llm_module, "OpenAI", return_value=fake):
            return LLMClient(LLM_CONFIG), fake

    def test_chat_returns_content(self):
        client, fake = self._client("你好")
        self.assertEqual(client.chat([{"role": "user", "content": "hi"}]), "你好")
        self.assertEqual(fake.chat.completions.create.call_args.kwargs["model"], "test-model")

    def test_chat_json_parses_plain(self):
        client, _ = self._client('{"score": 90}')
        self.assertEqual(
            client.chat_json([{"role": "user", "content": "hi"}]), {"score": 90}
        )

    def test_chat_json_strips_fences(self):
        client, _ = self._client('```json\n{"a": 1}\n```')
        self.assertEqual(client.chat_json([{"role": "user", "content": "hi"}]), {"a": 1})

    def test_missing_model_raises(self):
        with mock.patch.dict(os.environ, {"LLM_MODEL": ""}):
            with mock.patch.object(llm_module, "OpenAI", return_value=fake_openai_client("x")):
                with self.assertRaises(ValueError):
                    LLMClient({"llm": {"model": "", "temperature": 0.7, "max_tokens": 100}})

    def test_missing_api_key_raises(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with mock.patch.object(llm_module, "OpenAI", return_value=fake_openai_client("x")):
                with self.assertRaises(ValueError):
                    LLMClient(LLM_CONFIG)


class TestExtractJson(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(_extract_json('{"a":1}'), '{"a":1}')

    def test_fenced(self):
        self.assertEqual(_extract_json('```json\n{"a":1}\n```'), '{"a":1}')

    def test_empty(self):
        self.assertEqual(_extract_json(""), "")


class TestLLMRetry(unittest.TestCase):
    """V2.3 网络重试：临时网络错误有限重试，逻辑错误绝不重试。"""

    def setUp(self):
        self.env_patch = mock.patch.dict(os.environ, ENV, clear=False)
        self.env_patch.start()
        self.sleep_patch = mock.patch.object(llm_module.time, "sleep")
        self.sleep_mock = self.sleep_patch.start()

    def tearDown(self):
        self.sleep_patch.stop()
        self.env_patch.stop()

    def _client_with_side_effects(self, side_effects):
        """side_effects：create 每次调用按顺序返回值或抛异常。"""
        message = mock.Mock(content="恢复成功")
        completion = mock.Mock(choices=[mock.Mock(message=message)])
        client = mock.Mock()
        client.chat.completions.create.side_effect = side_effects
        with mock.patch.object(llm_module, "OpenAI", return_value=client):
            return LLMClient(LLM_CONFIG), client

    def test_connection_error_retries_then_succeeds(self):
        client, fake = self._client_with_side_effects([conn_error(), completion_ok()])
        self.assertEqual(client.chat([{"role": "user", "content": "hi"}]), "恢复成功")
        self.assertEqual(client.retry_count, 1)
        self.assertEqual(fake.chat.completions.create.call_count, 2)
        self.assertTrue(self.sleep_mock.called)  # 重试前确实等待了

    def test_connection_errors_exhaust_retries_then_raise(self):
        client, fake = self._client_with_side_effects(
            [conn_error(), conn_error(), conn_error()])
        with self.assertRaises(openai.APIConnectionError):
            client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(client.retry_count, 2)  # 重试 2 次后抛出原始错误
        self.assertEqual(fake.chat.completions.create.call_count, 3)  # 1 次原始 + 2 次重试
        self.assertEqual(client.call_count, 1)  # 逻辑调用只计一次

    def test_logic_error_not_retried(self):
        client, fake = self._client_with_side_effects([bad_request()])
        with self.assertRaises(openai.BadRequestError):
            client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(client.retry_count, 0)
        self.assertEqual(fake.chat.completions.create.call_count, 1)
        self.assertFalse(self.sleep_mock.called)

    def test_timeout_error_is_retryable(self):
        client, fake = self._client_with_side_effects(
            [openai.APITimeoutError(request=None), completion_ok()])
        self.assertEqual(client.chat([{"role": "user", "content": "hi"}]), "恢复成功")
        self.assertEqual(client.retry_count, 1)

    def test_truncated_json_retries_with_bigger_max_tokens(self):
        """输出被截断导致 JSON 解析失败：以 4 倍 max_tokens 重试一次。"""
        truncated = mock.Mock(content='{"ok": "未闭合')
        bad_completion = mock.Mock(choices=[mock.Mock(message=truncated)])
        good_json = mock.Mock(content='{"ok": true}')
        good_completion = mock.Mock(choices=[mock.Mock(message=good_json)])
        client = mock.Mock()
        client.chat.completions.create.side_effect = [bad_completion, good_completion]
        with mock.patch.object(llm_module, "OpenAI", return_value=client):
            c = LLMClient(LLM_CONFIG)
        self.assertEqual(c.chat_json([{"role": "user", "content": "hi"}], max_tokens=100),
                         {"ok": True})
        self.assertEqual(c.retry_count, 1)
        self.assertEqual(client.chat.completions.create.call_count, 2)
        self.assertEqual(client.chat.completions.create.call_args_list[1].kwargs["max_tokens"], 400)

    def test_truncated_json_twice_raises(self):
        truncated = mock.Mock(content='{"ok": "未闭合')
        bad_completion = mock.Mock(choices=[mock.Mock(message=truncated)])
        client = mock.Mock()
        client.chat.completions.create.side_effect = [bad_completion, bad_completion]
        with mock.patch.object(llm_module, "OpenAI", return_value=client):
            c = LLMClient(LLM_CONFIG)
        with self.assertRaises(json.JSONDecodeError):
            c.chat_json([{"role": "user", "content": "hi"}], max_tokens=100)
        self.assertEqual(client.chat.completions.create.call_count, 2)  # 只重试一次


def completion_ok():
    message = mock.Mock(content="恢复成功")
    return mock.Mock(choices=[mock.Mock(message=message)])


if __name__ == "__main__":
    unittest.main()
