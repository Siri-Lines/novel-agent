"""StoryAgent：建立 Story Bible（世界观唯一事实来源）。

只有本 Agent 允许修改 Story Bible（books.story_bible）及其派生表
（characters / locations / events / facts / plot_threads）。
"""
from core.story_bible import pick, save_story_bible

from .base import BaseAgent


class StoryAgent(BaseAgent):
    name = "story"

    def run(self, book_id: int) -> dict:
        row = self.db.execute(
            "SELECT idea FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None or not row["idea"]:
            raise ValueError(f"book {book_id} 不存在或尚未选定选题")

        bible = self.llm.chat_json(self.messages(idea=row["idea"]))
        bible = save_story_bible(self.db, book_id, bible)
        self._sync_tables(book_id, bible)
        return bible

    def _sync_tables(self, book_id: int, bible: dict) -> None:
        """把 Bible 拆解到各事实表，供 Writer / Consistency 检索。"""
        for table in ("characters", "locations", "events", "facts", "plot_threads"):
            self.db.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))

        for c in bible.get("characters", []):
            self.db.execute(
                "INSERT INTO characters (book_id, name, role, description) VALUES (?, ?, ?, ?)",
                (book_id, pick(c, "name"), pick(c, "role"), pick(c, "description")),
            )
        for loc in bible.get("locations", []):
            self.db.execute(
                "INSERT INTO locations (book_id, name, description) VALUES (?, ?, ?)",
                (book_id, pick(loc, "name"), pick(loc, "description")),
            )
        for ev in bible.get("timeline", []):
            self.db.execute(
                "INSERT INTO events (book_id, name, description, timeline_order) VALUES (?, ?, ?, ?)",
                (book_id, pick(ev, "event", "name"), pick(ev, "description"),
                 pick(ev, "order") or None),
            )
        for f in bible.get("factions", []):
            self.db.execute(
                "INSERT INTO facts (book_id, category, statement, source) VALUES (?, 'faction', ?, 'story_bible')",
                (book_id, f"{pick(f, 'name')}: {pick(f, 'description')}"),
            )
        if bible.get("power_system"):
            self.db.execute(
                "INSERT INTO facts (book_id, category, statement, source) VALUES (?, 'power_system', ?, 'story_bible')",
                (book_id, str(bible["power_system"])),
            )
        for g in bible.get("glossary", []):
            self.db.execute(
                "INSERT INTO facts (book_id, category, statement, source) VALUES (?, 'glossary', ?, 'story_bible')",
                (book_id, f"{pick(g, 'term')}: {pick(g, 'definition')}"),
            )
        for t in bible.get("unresolved_threads", []):
            self.db.execute(
                "INSERT INTO plot_threads (book_id, name, description, status) VALUES (?, ?, ?, 'OPEN')",
                (book_id, pick(t, "name"), pick(t, "description")),
            )
        for f in bible.get("forbidden_facts", []):
            self.db.execute(
                "INSERT INTO facts (book_id, category, statement, source) VALUES (?, 'forbidden', ?, 'story_bible')",
                (book_id, str(f)),
            )
        self.db.commit()
