"""PublisherAgent：整理最终投稿文件。

V1 仅支持本地 Markdown 导出（novels/<书名>/<书名>.md），
不做平台登录与投稿，不调用 LLM。
"""
import json
import re
from pathlib import Path

from core.config import resolve_path

from .base import BaseAgent


class PublisherAgent(BaseAgent):
    name = "publisher"

    def run(self, book_id: int) -> Path:
        book = self.db.execute(
            "SELECT * FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if book is None:
            raise ValueError(f"book {book_id} 不存在")
        chapters = self.db.execute(
            "SELECT * FROM chapters WHERE book_id = ? ORDER BY volume_no, chapter_no",
            (book_id,),
        ).fetchall()
        if not chapters:
            raise ValueError("该书没有章节，无法导出")

        reviews = self.db.execute(
            "SELECT agent, score, summary FROM reviews WHERE book_id = ? "
            "AND agent IN ('editor', 'consistency') ORDER BY id",
            (book_id,),
        ).fetchall()

        md = self._render_markdown(book, chapters, reviews)

        name = self._sanitize(book["title"] or f"book_{book_id}")
        folder = resolve_path(self.config["output"]["novels_dir"]) / name
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{name}.md"
        out.write_text(md, encoding="utf-8")
        return out

    @staticmethod
    def _sanitize(name: str) -> str:
        return re.sub(r'[<>:"/\\|?*\n\r\t]', "_", name).strip() or "unnamed"

    def _render_markdown(self, book, chapters, reviews) -> str:
        idea = json.loads(book["idea"] or "{}")
        bible = json.loads(book["story_bible"] or "{}")
        lines = [
            f"# {book['title']}",
            "",
            f"- 类型：{book['genre'] or '未定'}",
            "",
            "## 简介",
            "",
        ]
        blurb = str(idea.get("blurb") or "").strip()
        if blurb:
            lines += [blurb, ""]
        else:  # 旧数据兜底：无 blurb 时回退一句话 hook
            lines += [idea.get("hook") or idea.get("title") or "（无）", ""]
        if bible.get("premise"):
            lines += ["## 设定", "", bible["premise"], ""]
        lines += ["## 目录", ""]
        for i, ch in enumerate(chapters, 1):
            lines.append(f"{i}. {ch['title'] or ('第 ' + str(ch['chapter_no']) + ' 章')}")
        lines.append("")
        for ch in chapters:
            lines += [
                f"# {ch['title'] or ('第 ' + str(ch['chapter_no']) + ' 章')}",
                "",
                ch["content"] or "（本章无内容）",
                "",
            ]
        if reviews:
            lines += ["## 审稿记录", ""]
            for r in reviews:
                lines.append(f"- [{r['agent']}] 得分 {r['score']} — {r['summary']}")
            lines.append("")
        return "\n".join(lines)
