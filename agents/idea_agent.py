"""IdeaAgent：批量生成选题。

输入：市场分析结论（books.market_analysis）
输出：N 个候选选题，写入 books.idea（{"topic": ..., "ideas": [...]}）
"""
import json

from .base import BaseAgent


class IdeaAgent(BaseAgent):
    name = "idea"

    def run(self, book_id: int, count: int = 1) -> list[dict]:
        row = self.db.execute(
            "SELECT genre, idea, market_analysis FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"book {book_id} 不存在")

        result = self.llm.chat_json(self.messages(
            market_analysis=row["market_analysis"] or "（暂无市场分析）",
            count=count,
        ))
        ideas = (result.get("ideas") or [])[:count]
        if not ideas:
            raise RuntimeError("IdeaAgent 未生成任何选题")

        topic = json.loads(row["idea"] or "{}").get("topic", "")
        self.db.execute(
            "UPDATE books SET idea = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps({"topic": topic, "ideas": ideas}, ensure_ascii=False), book_id),
        )
        self.db.commit()
        return ideas
