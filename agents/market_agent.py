"""MarketAgent：市场/题材分析。

输入：题材方向（books.idea.topic）
输出：市场热度、读者画像、差异化建议，写入 books.market_analysis
"""
import json

from .base import BaseAgent


class MarketAgent(BaseAgent):
    name = "market"

    def run(self, book_id: int) -> dict:
        row = self.db.execute(
            "SELECT genre, idea FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"book {book_id} 不存在")
        payload = json.loads(row["idea"] or "{}")
        topic = payload.get("topic") or row["genre"] or "网文"

        analysis = self.llm.chat_json(self.messages(topic=topic, genre=row["genre"] or "未定"))
        self.db.execute(
            "UPDATE books SET market_analysis = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps(analysis, ensure_ascii=False), book_id),
        )
        self.db.commit()
        return analysis
