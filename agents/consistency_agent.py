"""ConsistencyAgent：检查人物、时间线、设定、伏笔、能力边界一致性。

输出：hard_conflicts / warnings / suggestions（chat_json）。
passed 只由 hard_conflicts 决定（质量问题归 Editor/Rewrite 处理），
写入 reviews 表（agent='consistency'）。只读 Story Bible。
"""
import json

from core.story_bible import load_story_bible

from .base import BaseAgent


class ConsistencyAgent(BaseAgent):
    name = "consistency"

    def run(self, chapter_id: int) -> dict:
        chapter = self.get_chapter(chapter_id)
        if not chapter["content"]:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        book_id = chapter["book_id"]
        bible = load_story_bible(self.db, book_id)
        card = json.loads(chapter["chapter_card"])

        facts = [self.row_to_dict(r) for r in self.db.execute(
            "SELECT category, statement FROM facts WHERE book_id = ?", (book_id,)
        ).fetchall()]
        threads = [self.row_to_dict(r) for r in self.db.execute(
            "SELECT name, description, status FROM plot_threads WHERE book_id = ?", (book_id,)
        ).fetchall()]

        result = self.llm.chat_json(self.messages(
            bible=json.dumps(bible, ensure_ascii=False),
            memory=self.memory_context(book_id, chapter["chapter_no"]),
            facts=json.dumps(facts, ensure_ascii=False),
            threads=json.dumps(threads, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            content=chapter["content"],
        ))
        hard_conflicts = result.get("hard_conflicts") or []
        result["hard_conflicts"] = hard_conflicts
        result["passed"] = not hard_conflicts  # 只有硬事实冲突才导致失败

        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (book_id, chapter_id, self.name, result.get("score"),
             json.dumps(result, ensure_ascii=False),
             f"一致性 {'通过' if result['passed'] else '未通过'}（硬冲突 {len(hard_conflicts)} 个，"
             f"score {result.get('score')}）"),
        )
        self.db.commit()
        return result
