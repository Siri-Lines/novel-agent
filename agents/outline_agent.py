"""OutlineAgent：生成全书/卷/章节大纲与 Chapter Card。

Chapter Card 回答"这一章为什么值得读、哪些信息必须呈现、哪些绝对不能现在说"，
存入 chapters.chapter_card。
"""
import json

from core.repetition import directives_text, persistent_patterns
from core.story_bible import load_story_bible
from core.suspense import ledger_text, suspense_ledger
from core.timeline import coord_text, load_prev_card

from .base import BaseAgent

CHAPTER_CARD_KEYS = (
    "chapter_no", "title", "reader_goal", "opening_hook", "protagonist_goal",
    "protagonist_emotion", "opponent_goal", "core_conflict", "main_event",
    "information_revealed", "information_hidden", "power_system_change",
    "emotional_curve", "payoff", "foreshadowing_added", "foreshadowing_paid",
    "next_chapter_question", "max_words", "characters", "locations",
    "time_anchor", "previous_chapter_time", "chapter_time_span",
    "elapsed_days", "duration_hours",
)


class OutlineAgent(BaseAgent):
    name = "outline"

    def run(self, book_id: int, chapter_no: int = 1,
            chapter_id: int | None = None, gate_feedback: dict | None = None) -> tuple[int, dict]:
        """生成 Chapter Card。首次生成插入新章节行；重试（chapter_id 给定）时
        更新同一行 chapter_card，并把 Card Gate 失败原因注入 Prompt 要求逐条修复。

        V2.8 P0：连续 ≥2 章被 Novelty 标记的过度模式以硬性指令注入
        （与质检反馈同级），治理"检测层报警但无链路"的断点。
        V2.11：悬念账本（unresolved_questions 跨章追踪）注入，
        拖延悬念（连续多章未了结）标注为必须推进或兑现。
        """
        bible = load_story_bible(self.db, book_id)
        prev_card = load_prev_card(self.db, book_id, chapter_no)
        repetition = persistent_patterns(self.db, book_id, chapter_no, min_streak=2)
        ledger = suspense_ledger(self.db, book_id, chapter_no)
        card = self.llm.chat_json(self.messages(
            bible=json.dumps(bible, ensure_ascii=False),
            chapter_no=chapter_no,
            memory=self.memory_context(book_id, chapter_no),
            gate_feedback=json.dumps(gate_feedback, ensure_ascii=False) if gate_feedback else "无",
            repetition_directives=directives_text(repetition),
            suspense_ledger=ledger_text(ledger),
            prev_time_coord=coord_text(prev_card) if prev_card else
            "（本章为第一章，elapsed_days 从 0 起算）",
        ))
        missing = [k for k in CHAPTER_CARD_KEYS if k not in card]
        if missing:
            raise ValueError(f"Chapter Card 缺少字段: {missing}")
        card["chapter_no"] = chapter_no
        try:
            card["max_words"] = int(card.get("max_words") or 3500)
        except (TypeError, ValueError):
            card["max_words"] = 3500

        if chapter_id is None:
            cur = self.db.execute(
                "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, status) "
                "VALUES (?, 1, ?, ?, ?, 'OUTLINED')",
                (book_id, chapter_no, card.get("title", ""), json.dumps(card, ensure_ascii=False)),
            )
            self.db.commit()
            return cur.lastrowid, card

        self.db.execute(
            "UPDATE chapters SET title = ?, chapter_card = ?, "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (card.get("title", ""), json.dumps(card, ensure_ascii=False), chapter_id),
        )
        self.db.commit()
        return chapter_id, card
