"""Pipeline 状态机与流程编排。

- Stage / FORWARD / FALLBACK / Pipeline：书籍阶段状态机（books.status）
- PipelineRunner：统一编排各阶段，调用对应 Agent 并持久化结果。
  Agent 之间不直接互相调用，一切流程由本模块管理。
"""
import json
from enum import Enum
from pathlib import Path

from agents import AGENT_REGISTRY


class Stage(Enum):
    IDEA = "IDEA"                            # 选题生成
    SELECTED = "SELECTED"                    # 人工选定选题
    WORLD_BUILT = "WORLD_BUILT"              # Story Bible 完成
    OUTLINED = "OUTLINED"                    # 大纲完成
    WRITING = "WRITING"                      # 章节写作
    EDITING = "EDITING"                      # AI 审稿
    CONSISTENCY_CHECK = "CONSISTENCY_CHECK"  # 一致性检查
    HUMAN_REVIEW = "HUMAN_REVIEW"            # 人工复核
    APPROVED = "APPROVED"                    # 定稿
    EXPORTED = "EXPORTED"                    # 已导出


FORWARD = {
    Stage.IDEA: Stage.SELECTED,
    Stage.SELECTED: Stage.WORLD_BUILT,
    Stage.WORLD_BUILT: Stage.OUTLINED,
    Stage.OUTLINED: Stage.WRITING,
    Stage.WRITING: Stage.EDITING,
    Stage.EDITING: Stage.CONSISTENCY_CHECK,
    Stage.CONSISTENCY_CHECK: Stage.HUMAN_REVIEW,
    Stage.HUMAN_REVIEW: Stage.APPROVED,
    Stage.APPROVED: Stage.EXPORTED,
}

# 失败回退目标：默认回到上一阶段
FALLBACK = {
    Stage.EDITING: Stage.WRITING,
    Stage.CONSISTENCY_CHECK: Stage.EDITING,
    Stage.HUMAN_REVIEW: Stage.CONSISTENCY_CHECK,
}

# 重写触发阈值：任一评分低于阈值即触发定点重写（严重问题优先）
REWRITE_SCORE_THRESHOLDS = {
    "commercial_score": 65,
    "hook_score": 65,
    "protagonist_agency_score": 65,
    "power_system_score": 65,
    "next_chapter_pull_score": 65,
    "ai_flavor_score": 55,
}


def _review_score(review: dict, key: str) -> float:
    try:
        return float(review.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


class CardGateFailedError(RuntimeError):
    """Chapter Card 连续未通过 Card Gate，章节未进入 Writer（V2.3）。

    attempts 保留每次质检结果（含失败原因），供上层报告与清理。
    conflict_summary（V2.7 策略2）为去重合并后的最小冲突集：
    两次尝试的全部 hard_errors 按 (check, description) 去重，
    附 fix_hint，供人工决策（Ch10 式升级路径）。
    """

    def __init__(self, message: str, attempts: list[dict] | None = None,
                 conflict_summary: list[dict] | None = None):
        super().__init__(message)
        self.attempts = attempts or []
        self.conflict_summary = conflict_summary or []


def summarize_gate_conflicts(attempts: list[dict]) -> list[dict]:
    """把多次质检的 hard_errors 去重合并为最小冲突集（零 LLM，纯代码）。"""
    seen: dict[tuple, dict] = {}
    for gate in attempts:
        for err in gate.get("hard_errors") or []:
            key = (err.get("check"), err.get("description"))
            if key not in seen:
                seen[key] = {
                    "check": err.get("check"),
                    "description": err.get("description"),
                    "evidence": err.get("evidence") or "",
                    "fix_hint": err.get("fix_hint") or "",
                }
    return list(seen.values())


def need_rewrite(review: dict) -> bool:
    """判断评审是否需要触发定点重写：严重问题优先 + 综合评分辅助。

    硬触发：任一关键评分低于阈值 / 信息过载 / 高严重度突兀专有名词 / Editor 指出核心剧情缺陷。
    overall >= 75 且无硬触发 → 不重写；overall < 75 → 以 Editor 的 rewrite_recommended 为准。
    """
    for key, threshold in REWRITE_SCORE_THRESHOLDS.items():
        if _review_score(review, key) < threshold:
            return True
    if review.get("information_overload"):
        return True
    if review.get("abrupt_terms_severity") == "high":
        return True
    if review.get("core_flaw"):
        return True
    if review.get("length_verdict") == "OVER_TARGET":
        return True  # 超篇幅且 Editor 判定为明显水字数
    if _review_score(review, "overall_score") >= 75:
        return False
    return bool(review.get("rewrite_recommended"))


class Pipeline:
    def __init__(self, db, allow_fallback: bool = True):
        self.db = db
        self.allow_fallback = allow_fallback

    @property
    def stages(self) -> list[Stage]:
        return list(Stage)

    def current_stage(self, book_id: int) -> Stage:
        row = self.db.execute(
            "SELECT status FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"book {book_id} 不存在")
        return Stage(row["status"])

    def advance(self, book_id: int) -> Stage:
        current = self.current_stage(book_id)
        if current not in FORWARD:
            raise ValueError(f"{current.value} 是终态，无法推进")
        return self.set_stage(book_id, FORWARD[current])

    def fallback(self, book_id: int) -> Stage:
        """阶段失败时回退到上一阶段（受 pipeline.allow_fallback 控制）。"""
        if not self.allow_fallback:
            raise RuntimeError("当前配置禁止回退（config.yaml: pipeline.allow_fallback）")
        current = self.current_stage(book_id)
        if current not in FALLBACK:
            raise ValueError(f"{current.value} 阶段不支持回退")
        return self.set_stage(book_id, FALLBACK[current])

    def set_stage(self, book_id: int, stage: Stage) -> Stage:
        self.db.execute(
            "UPDATE books SET status = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (stage.value, book_id),
        )
        self.db.commit()
        return stage


class PipelineRunner:
    """单章生产链编排：创建 Book → 选题 → Story Bible → Chapter Card → Card Gate → 写作 → 审稿 → 一致性 → 导出。"""

    MAX_REWRITES = 2  # 初稿 + 最多 2 次定点重写，禁止无限循环
    DEFAULT_CARD_ATTEMPTS = 2  # 章卡生成总次数上限（初始 1 次 + 重试 1 次），两次失败即 CARD_GATE_FAILED

    def __init__(self, db, llm, config):
        self.db = db
        self.config = config
        self.pipeline = Pipeline(
            db, allow_fallback=config.get("pipeline", {}).get("allow_fallback", True)
        )
        self.agents = {name: cls(llm, db, config) for name, cls in AGENT_REGISTRY.items()}
        self.max_card_attempts = int(
            config.get("card_gate", {}).get("max_attempts", self.DEFAULT_CARD_ATTEMPTS)
        )

    # ---- 内部工具 ----

    def _book(self, book_id: int):
        row = self.db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if row is None:
            raise ValueError(f"book {book_id} 不存在")
        return row

    def _chapter_book(self, chapter_id: int) -> int:
        row = self.db.execute(
            "SELECT book_id FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"chapter {chapter_id} 不存在")
        return row["book_id"]

    def _require_stage(self, book_id: int, stage: Stage) -> None:
        current = self.pipeline.current_stage(book_id)
        if current != stage:
            raise RuntimeError(
                f"book {book_id} 当前阶段 {current.value}，需要 {stage.value}"
            )

    # ---- 流程步骤 ----

    def create_book(self, title: str = "未命名", genre: str = "", topic: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO books (title, genre, idea) VALUES (?, ?, ?)",
            (title, genre, json.dumps({"topic": topic}, ensure_ascii=False)),
        )
        self.db.commit()
        return cur.lastrowid

    def analyze_market(self, book_id: int) -> dict:
        self._require_stage(book_id, Stage.IDEA)
        return self.agents["market"].run(book_id)

    def generate_ideas(self, book_id: int, count: int = 1) -> list[dict]:
        self._require_stage(book_id, Stage.IDEA)
        return self.agents["idea"].run(book_id, count=count)

    def select_idea(self, book_id: int, index: int = 0) -> dict:
        self._require_stage(book_id, Stage.IDEA)
        payload = json.loads(self._book(book_id)["idea"] or "{}")
        ideas = payload.get("ideas", [])
        if not ideas:
            raise RuntimeError("尚未生成选题，请先执行 generate_ideas")
        if not 0 <= index < len(ideas):
            raise ValueError(f"选题序号 {index} 越界（共 {len(ideas)} 个）")
        idea = ideas[index]
        self.db.execute(
            "UPDATE books SET idea = ?, title = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps(idea, ensure_ascii=False),
             idea.get("title") or self._book(book_id)["title"], book_id),
        )
        self.db.commit()
        self.pipeline.advance(book_id)  # IDEA -> SELECTED
        return idea

    def build_story_bible(self, book_id: int) -> dict:
        self._require_stage(book_id, Stage.SELECTED)
        bible = self.agents["story"].run(book_id)
        self.pipeline.advance(book_id)  # -> WORLD_BUILT
        return bible

    def generate_chapter_card(self, book_id: int, chapter_no: int = 1) -> tuple[int, dict]:
        self._require_stage(book_id, Stage.WORLD_BUILT)
        chapter_id, card, _gate, _attempts = self._outline_with_gate(book_id, chapter_no)
        self.pipeline.advance(book_id)  # -> OUTLINED
        return chapter_id, card

    def _outline_with_gate(self, book_id: int, chapter_no: int) -> tuple[int, dict, dict, list[dict]]:
        """章卡生成 + Card Gate 闭环（V2.3 第一阶段核心）。

        质检失败时把失败原因反馈给 Outline 重新生成，最多 max_card_attempts 次；
        全部失败 → 章节标记 CARD_GATE_FAILED，抛出 CardGateFailedError，
        Writer 绝不被调用来"拯救坏章卡"。
        """
        chapter_id, card = None, None
        gate_feedback = None
        attempts: list[dict] = []
        for attempt in range(1, self.max_card_attempts + 1):
            chapter_id, card = self.agents["outline"].run(
                book_id, chapter_no=chapter_no,
                chapter_id=chapter_id, gate_feedback=gate_feedback,
            )
            gate = self.agents["card_gate"].run(book_id, chapter_id, card, attempt=attempt)
            attempts.append(gate)
            if gate["passed"]:
                return chapter_id, card, gate, attempts
            gate_feedback = {
                "original_card": card,
                "hard_errors": gate["hard_errors"],
                "warnings": gate["warnings"],
                "suggestions": gate["suggestions"],
                "feedback_for_outline": gate["feedback_for_outline"],
            }

        self.db.execute(
            "UPDATE chapters SET status = 'CARD_GATE_FAILED', "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (chapter_id,),
        )
        self.db.commit()
        raise CardGateFailedError(
            f"book {book_id} 第 {chapter_no} 章 Chapter Card 连续 {self.max_card_attempts} 次未通过 Card Gate，"
            f"未进入 Writer",
            attempts=attempts,
            conflict_summary=summarize_gate_conflicts(attempts),
        )

    def write_chapter(self, chapter_id: int) -> str:
        book_id = self._chapter_book(chapter_id)
        self._require_stage(book_id, Stage.OUTLINED)
        content = self.agents["writer"].run(chapter_id)
        self.pipeline.advance(book_id)  # -> WRITING
        return content

    def review_chapter(self, chapter_id: int) -> dict:
        book_id = self._chapter_book(chapter_id)
        self._require_stage(book_id, Stage.WRITING)
        review = self.agents["editor"].run(chapter_id)
        self.pipeline.advance(book_id)  # -> EDITING
        return review

    def edit_chapter(self, chapter_id: int) -> dict:
        """编辑闭环：初稿评审 → 定点重写（最多 MAX_REWRITES 次）→ 最佳版本落库 → 进入 EDITING。

        重写变差（总分明显下降或 should_accept=false）时保留上一版本并停止，
        不会默认最后一版最好。每次评审（含重写稿）都持久化到 reviews 表。
        """
        book_id = self._chapter_book(chapter_id)
        self._require_stage(book_id, Stage.WRITING)

        row = self.db.execute(
            "SELECT content FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        versions = {"original": row["content"] or ""}
        reviews: dict[str, dict] = {}

        # Card Compliance（V2.4 Phase A）：Writer 之后、首次评审之前检查正文是否越界执行章卡。
        # 只留痕（reviews agent='card_compliance'），不阻断、不触发重写、不影响任何判定。
        compliance = self.agents["editor"].check_card_compliance(
            chapter_id, content=versions["original"]
        )
        review = self.agents["editor"].run(
            chapter_id, content=versions["original"], version_label="original"
        )
        reviews["original"] = review
        current_label = "original"

        for i in range(1, self.MAX_REWRITES + 1):
            if not need_rewrite(review):
                break
            label = f"rewrite_{i}"
            content = self.agents["writer"].rewrite(chapter_id, review)
            versions[label] = content
            new_review = self.agents["editor"].run(
                chapter_id, content=content, version_label=label, compare_with=review
            )
            reviews[label] = new_review
            if self._rewrite_worse(review, new_review):
                break  # 重写变差：保留上一版本，不再继续
            review = new_review
            current_label = label

        self.db.execute(
            "UPDATE chapters SET content = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (versions[current_label], chapter_id),
        )
        self.db.commit()
        self.pipeline.advance(book_id)  # WRITING -> EDITING
        return {
            "final_review": review,
            "final_version": current_label,
            "rewrite_count": len(versions) - 1,
            "all_reviews": reviews,
            "compliance": compliance,
        }

    @staticmethod
    def _rewrite_worse(prev: dict, new: dict) -> bool:
        try:
            old_score = float(prev.get("overall_score") or 0)
            new_score = float(new.get("overall_score") or 0)
        except (TypeError, ValueError):
            return True
        if new_score < old_score - 3:  # 总分明显下降
            return True
        return new.get("should_accept") is False  # Editor 判定引入严重新问题

    def check_consistency(self, chapter_id: int) -> dict:
        book_id = self._chapter_book(chapter_id)
        self._require_stage(book_id, Stage.EDITING)
        result = self.agents["consistency"].run(chapter_id)
        self.pipeline.advance(book_id)  # -> CONSISTENCY_CHECK
        if not result["passed"]:
            self.pipeline.fallback(book_id)  # 未通过 -> 回到 EDITING
        return result

    def produce_next_chapter(self, book_id: int, chapter_no: int) -> dict:
        """连续生产下一章：章卡 → 写作 → 编辑闭环 → 一致性 → Chapter Memory → Novelty 检查。

        要求上一章已通过一致性（阶段 CONSISTENCY_CHECK 或其后）。
        """
        if chapter_no < 2:
            raise ValueError("produce_next_chapter 只用于第 2 章及以后")
        current = self.pipeline.current_stage(book_id)
        if current not in (Stage.CONSISTENCY_CHECK, Stage.HUMAN_REVIEW, Stage.APPROVED, Stage.EXPORTED):
            raise RuntimeError(
                f"book {book_id} 当前阶段 {current.value}，无法开始第 {chapter_no} 章（上一章须已通过一致性检查）"
            )
        existing = self.db.execute(
            "SELECT id FROM chapters WHERE book_id = ? AND chapter_no = ?",
            (book_id, chapter_no),
        ).fetchone()
        if existing:
            raise ValueError(f"book {book_id} 第 {chapter_no} 章已存在")

        self.pipeline.set_stage(book_id, Stage.OUTLINED)
        chapter_id, card, gate, gate_attempts = self._outline_with_gate(book_id, chapter_no)
        content = self.agents["writer"].run(chapter_id)
        self.pipeline.advance(book_id)  # OUTLINED -> WRITING
        edit = self.edit_chapter(chapter_id)  # WRITING -> EDITING
        consistency = self.check_consistency(chapter_id)  # EDITING -> CONSISTENCY_CHECK
        memory = self.agents["editor"].remember(chapter_id)
        novelty = self.agents["editor"].check_novelty(chapter_id)
        return {
            "chapter_id": chapter_id,
            "chapter_no": chapter_no,
            "card": card,
            "content": content,
            "edit": edit,
            "consistency": consistency,
            "memory": memory,
            "novelty": novelty,
            "card_gate": gate,
            "card_gate_attempts": len(gate_attempts),
        }

    def backfill_chapter_memory(self, book_id: int) -> list[int]:
        """为缺少 Chapter Memory 的已有章节补生成记忆与 Novelty 检查。返回补生成的章号。"""
        rows = self.db.execute(
            "SELECT c.id, c.chapter_no FROM chapters c "
            "WHERE c.book_id = ? AND c.content IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.chapter_id = c.id AND r.agent = 'memory') "
            "ORDER BY c.chapter_no",
            (book_id,),
        ).fetchall()
        for r in rows:
            self.agents["editor"].remember(r["id"])
            self.agents["editor"].check_novelty(r["id"])
        return [r["chapter_no"] for r in rows]

    def approve(self, book_id: int) -> None:
        """人工复核通过（demo 中自动调用）。"""
        self._require_stage(book_id, Stage.CONSISTENCY_CHECK)
        self.pipeline.set_stage(book_id, Stage.HUMAN_REVIEW)
        self.pipeline.advance(book_id)  # HUMAN_REVIEW -> APPROVED

    def export_book(self, book_id: int) -> Path:
        self._require_stage(book_id, Stage.APPROVED)
        path = self.agents["publisher"].run(book_id)
        self.pipeline.advance(book_id)  # -> EXPORTED
        return path
