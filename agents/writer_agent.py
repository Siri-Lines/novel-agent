"""WriterAgent：根据 Chapter Card 写章节正文 + 定点重写。

每次写作必须读取：Story Bible、本章 Chapter Card、前文摘要。
禁止修改 Story Bible 及其派生表，只写 chapters.content。
篇幅规则：target 为参考值，min/max 为软区间，剧情完整性优先。
rewrite() 只返回新正文不落库，由编辑闭环决定版本取舍。
"""
import json

from core.story_bible import load_story_bible

from .base import BaseAgent


class WriterAgent(BaseAgent):
    name = "writer"

    def run(self, chapter_id: int) -> str:
        chapter = self.get_chapter(chapter_id)
        book_id = chapter["book_id"]
        bible = load_story_bible(self.db, book_id)
        card = json.loads(chapter["chapter_card"])

        prev_rows = self._prev_rows(self.db, book_id, chapter["chapter_no"])
        writing = self.config.get("writing", {})
        target_words = writing.get("target_words", 3000)
        min_words = writing.get("min_words", 2500)
        max_words = card.get("max_words") or writing.get("max_words", 3500)

        content = self.llm.chat(self.messages(
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            hidden_info_boundary=self._hidden_info_boundary(card),
            memory=self.memory_context(book_id, chapter["chapter_no"]),
            prev_summary=self._prev_summary(prev_rows),
            target_words=target_words,
            min_words=min_words,
            max_words=max_words,
        ))
        self.db.execute(
            "UPDATE chapters SET content = ?, status = 'DRAFT', updated_at = datetime('now','localtime') WHERE id = ?",
            (content, chapter_id),
        )
        self.db.commit()
        return content

    def rewrite(self, chapter_id: int, review: dict) -> str:
        """定点重写（Surgical Revision）：只修 Editor 指出的问题，保留已成立的内容。

        返回新正文，不落库——由 PipelineRunner.edit_chapter 比较版本后写入最佳版本。
        """
        chapter = self.get_chapter(chapter_id)
        book_id = chapter["book_id"]
        bible = load_story_bible(self.db, book_id)
        card = json.loads(chapter["chapter_card"])

        prev_rows = self._prev_rows(self.db, book_id, chapter["chapter_no"])
        writing = self.config.get("writing", {})
        target_words = writing.get("target_words", 3000)
        min_words = writing.get("min_words", 2500)
        max_words = card.get("max_words") or writing.get("max_words", 3500)

        return self.llm.chat(self.messages_from(
            system_key="rewrite_system", user_key="rewrite_user",
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            hidden_info_boundary=self._hidden_info_boundary(card),
            prev_summary=self._prev_summary(prev_rows),
            original_chapter=chapter["content"] or "",
            editor_review=json.dumps(review, ensure_ascii=False),
            target_words=target_words,
            min_words=min_words,
            max_words=max_words,
        ))

    def split(self, chapter_id: int, review: dict) -> str:
        """拆章重写（Split Revision，V2.10）：把超限章节拆为上下两个小章。

        返回以 ---SPLIT--- 分界的完整文本，不落库——由 PipelineRunner 校验
        分界标记、两侧字数与体量均衡后，才决定是否拆成两行落库。
        """
        chapter = self.get_chapter(chapter_id)
        book_id = chapter["book_id"]
        bible = load_story_bible(self.db, book_id)
        card = json.loads(chapter["chapter_card"])

        writing = self.config.get("writing", {})
        max_words = card.get("max_words") or writing.get("max_words", 3500)

        return self.llm.chat(self.messages_from(
            system_key="split_system", user_key="split_user",
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            hidden_info_boundary=self._hidden_info_boundary(card),
            original_chapter=chapter["content"] or "",
            split_instruction=json.dumps(review, ensure_ascii=False),
            max_words=max_words,
        ))

    @staticmethod
    def _hidden_info_boundary(card: dict) -> str:
        """由 information_hidden 逐条渲染"可以怀疑、不能确认"的负向约束（V2.4）。"""
        items = card.get("information_hidden") or []
        if not items:
            return "（本章无隐藏信息约束）"
        lines = ["原则：可以让读者怀疑，不能让正文替读者确认。"]
        for i, item in enumerate(items, 1):
            lines.append(f"{i}. 《{item}》")
            lines.append("   允许：行为异常、环境线索、不完整信息、欲言又止、"
                         "文学留白等自然暗示，让读者产生怀疑。")
            lines.append("   禁止：旁白、对白、内心独白用确定性语言直接说出或确认该隐藏事实。")
        return "\n".join(lines)

    @staticmethod
    def _prev_rows(db, book_id: int, chapter_no: int):
        return db.execute(
            "SELECT chapter_no, title, chapter_card, content FROM chapters "
            "WHERE book_id = ? AND chapter_no < ? ORDER BY chapter_no",
            (book_id, chapter_no),
        ).fetchall()

    @staticmethod
    def _prev_summary(prev_rows) -> str:
        """上一章结尾原文（语感衔接用）；结构化记忆由 memory_context 提供。"""
        if not prev_rows:
            return "（第一章，无前文）"
        r = prev_rows[-1]
        return f"第 {r['chapter_no']} 章《{r['title'] or ''}》结尾：\n{(r['content'] or '')[-800:]}"
