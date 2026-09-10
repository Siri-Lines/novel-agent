"""Agent 基类：依赖注入 + Prompt 加载与渲染。"""
import json
import re
import sqlite3
from pathlib import Path
from string import Template

import yaml

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


class BaseAgent:
    name = "base"

    def __init__(self, llm, db, config):
        self.llm = llm        # LLMClient：统一模型调用入口
        self.db = db          # sqlite3.Connection
        self.config = config  # config.yaml 内容

    def load_prompt(self, key: str | None = None):
        """加载 prompts/<agent_name>.yaml。"""
        data = yaml.safe_load(
            (PROMPTS_DIR / f"{self.name}.yaml").read_text(encoding="utf-8")
        )
        return data if key is None else data[key]

    @staticmethod
    def render(template: str, **ctx) -> str:
        """用 $var 占位符渲染模板（容忍缺失变量）。"""
        return Template(template).safe_substitute(**ctx)

    def messages(self, **ctx) -> list[dict]:
        """按 prompts/<name>.yaml 的 system/user 组装消息，ctx 为模板变量。"""
        return self.messages_from("system", "user", **ctx)

    def messages_from(self, system_key: str, user_key: str, **ctx) -> list[dict]:
        """按指定的 system/user 模板键组装消息（如重写模式）。"""
        data = self.load_prompt()
        messages = [{"role": "system", "content": data.get(system_key, "")}]
        user_text = self.render(data.get(user_key, ""), **ctx)
        if user_text.strip():
            messages.append({"role": "user", "content": user_text})
        return messages

    def get_chapter(self, chapter_id: int) -> sqlite3.Row:
        row = self.db.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"chapter {chapter_id} 不存在")
        return row

    @staticmethod
    def row_to_dict(row) -> dict:
        return {k: row[k] for k in row.keys()}

    @staticmethod
    def count_words(text: str) -> int:
        """非空白字符数（中文网文字数口径）。"""
        return len(re.sub(r"\s", "", text or ""))

    def memory_context(self, book_id: int, before_chapter_no: int | None = None) -> str:
        """聚合某书（某章之前）的 Chapter Memory 为 JSON 文本，供各 Agent 注入 Prompt。"""
        sql = (
            "SELECT r.issues FROM reviews r JOIN chapters c ON r.chapter_id = c.id "
            "WHERE r.book_id = ? AND r.agent = 'memory'"
        )
        params: list = [book_id]
        if before_chapter_no is not None:
            sql += " AND c.chapter_no < ?"
            params.append(before_chapter_no)
        sql += " ORDER BY c.chapter_no"
        rows = self.db.execute(sql, params).fetchall()
        if not rows:
            return "（无前文记忆）"
        return json.dumps([json.loads(r["issues"]) for r in rows], ensure_ascii=False)

    def run(self, *args, **kwargs):
        raise NotImplementedError(f"{self.__class__.__name__} 尚未实现")
