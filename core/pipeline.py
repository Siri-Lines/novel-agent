"""Pipeline 状态机与流程编排。

- Stage / FORWARD / FALLBACK / Pipeline：书籍阶段状态机（books.status）
- PipelineRunner：统一编排各阶段，调用对应 Agent 并持久化结果。
  Agent 之间不直接互相调用，一切流程由本模块管理。
"""
import json
from enum import Enum
from pathlib import Path

from agents import AGENT_REGISTRY
from core.retrieval import RetrievalClient
from core.title_check import check_title

# Writer 章卡冲突上报标记（V2.11）：正文开头单独一行 OUTLINE_CONFLICT: <原因>
OUTLINE_CONFLICT_MARKER = "OUTLINE_CONFLICT:"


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


class OutlineConflictError(RuntimeError):
    """Writer 上报章卡冲突（V2.11）：章卡与 Bible/前文记忆矛盾，无法忠实执行。

    正文不生成（或只输出了上报行），章节标记 OUTLINE_CONFLICT，
    阶段停留 OUTLINED——修复方向是大纲层（改章卡），不是正文层。
    reason 为 Writer 给出的一句话矛盾说明。
    """

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        self.reason = reason


def detect_outline_conflict(content: str) -> str | None:
    """检测 Writer 输出是否为章卡冲突上报行；是则返回原因，否则 None。

    判定：首个非空行以 OUTLINE_CONFLICT: 开头（零 token，确定性）。
    """
    for line in (content or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(OUTLINE_CONFLICT_MARKER):
            return stripped[len(OUTLINE_CONFLICT_MARKER):].strip() or "（未说明原因）"
        break  # 只看首个非空行
    return None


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
        # 检索工具层（V2.8 P1a）：retrieval.enabled 时构建共享客户端并注入 market；
        # 未启用时保持 None——所有检索路径降级运行，不产生任何网络请求（测试默认态）。
        retrieval_cfg = config.get("retrieval") or {}
        self.retrieval = RetrievalClient(retrieval_cfg) if retrieval_cfg.get("enabled") else None
        if self.retrieval is not None:
            self.agents["market"].retrieval = self.retrieval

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

    def _reject_outline_conflict(self, chapter_id: int, content: str) -> None:
        """Writer 上报章卡冲突（V2.11）：标记章节并抛错，不进入审稿链。

        冲突修复方向是大纲层（章卡与 Bible/前文记忆的矛盾），不是正文层——
        正文绝不被用来"圆"设定矛盾。阶段停留 OUTLINED，由上层决定重生成章卡。
        """
        reason = detect_outline_conflict(content)
        if reason is None:
            return
        row = self.db.execute(
            "SELECT book_id, chapter_no FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        self.db.execute(
            "UPDATE chapters SET status = 'OUTLINE_CONFLICT', "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (chapter_id,),
        )
        self.db.commit()
        raise OutlineConflictError(
            f"book {row['book_id']} 第 {row['chapter_no']} 章 Writer 上报章卡冲突：{reason}。"
            "章节已标记 OUTLINE_CONFLICT——修复方向是章卡（大纲层），不是正文",
            reason=reason,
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

    def verify_ideas(self, book_id: int) -> list[dict]:
        """选题检索验证（V2.8 P1a 选题两层分离第二步：生成 → 检索查重 → 人工选定）。

        对每个候选书名执行 DDG 查重（零 LLM，纯代码判定），把 title_check
        （risk / exact_matches / near_matches / results）写回 books.idea 的对应
        候选。只供给证据，不拦截、不改判定——选题决策权在人（select_idea）。
        """
        self._require_stage(book_id, Stage.IDEA)
        payload = json.loads(self._book(book_id)["idea"] or "{}")
        ideas = payload.get("ideas", [])
        if not ideas:
            raise RuntimeError("尚未生成选题，请先执行 generate_ideas")
        for idea in ideas:
            title = str(idea.get("title") or "").strip()
            if not title:
                idea["title_check"] = {"risk": "unknown", "error": "候选选题缺少书名",
                                       "results": []}
            elif self.retrieval is None:
                idea["title_check"] = {
                    "risk": "unknown",
                    "error": "检索未启用（config.yaml: retrieval.enabled）",
                    "results": [],
                }
            else:
                idea["title_check"] = check_title(self.retrieval, title)
        self.db.execute(
            "UPDATE books SET idea = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), book_id),
        )
        self.db.commit()
        return ideas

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
        self._reject_outline_conflict(chapter_id, content)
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
            "SELECT content, chapter_card FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        versions = {"original": row["content"] or ""}
        reviews: dict[str, dict] = {}
        card = json.loads(row["chapter_card"] or "{}")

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

        # 定向治理 pass（V2.8 P2a/P2b）：篇幅压缩、文风重写。
        # 确定性字段触发，不占 MAX_REWRITES 常规预算，各一次机会，变差即回退。
        targeted_passes: list[str] = []
        for label, plan in (("compress_1", self._compress_plan(card, review)),
                            ("style_1", self._style_plan(review))):
            if plan is None:
                continue
            targeted_passes.append(label)
            review, accepted = self._run_targeted_pass(
                chapter_id, label, plan, review, versions, reviews
            )
            if accepted:
                current_label = label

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

        # 拆章 pass（V2.10）：压缩/重写后终版仍超硬上限 → 拆为（上）（下）两个小章。
        # 拆分保剧情连贯，优先于二次压缩；标记无效/两侧失衡/评审变差 → 整体回退。
        split_extra = None
        if self._split_plan(card, review) is not None:
            targeted_passes.append("split_1")
            split = self._run_split_pass(chapter_id, card, review, versions, reviews)
            if split:
                review = split["review"]
                current_label = "split_1"
                split_extra = split["extra_chapter"]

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
            "targeted_passes": targeted_passes,
            "all_reviews": reviews,
            "compliance": compliance,
            "split_extra_chapter": split_extra,
        }

    # ---- 定向治理 pass（V2.8 P2a/P2b）----

    def _compress_plan(self, card: dict, review: dict) -> dict | None:
        """P2a 篇幅硬约束：word_count 超 max_words × hard_over_ratio → 定向压缩评审。

        触发条件是纯算术（Book #9 三章 4342/4263/3719 vs 上限 3500 型超卡），
        不依赖 Editor 的 length_verdict。自然小幅超出（剧情完整优先）不触发。
        """
        writing = self.config.get("writing", {})
        max_words = card.get("max_words") or writing.get("max_words", 3500)
        try:
            ratio = float(writing.get("hard_over_ratio", 1.15) or 1.15)
            word_count = int(review.get("word_count") or 0)
        except (TypeError, ValueError):
            return None
        if word_count <= max_words * ratio:
            return None
        target_words = writing.get("target_words", 3000)
        over_pct = round(word_count / max_words * 100 - 100)
        focused = dict(review)
        focused["problems"] = [
            f"[篇幅硬约束] 当前 {word_count} 字，超出上限 {max_words} 字 {over_pct}%"
            f"（硬阈值 {round(ratio * 100)}%），判定为明显水字数"
        ]
        focused["revision_suggestions"] = [
            f"压缩到 {target_words} 字左右（不得超过 {max_words} 字）：删除重复渲染、"
            "原地空转的对话、与主线无关的过场描写；保留全部剧情节拍、伏笔与信息释放节奏；"
            "保留全部心理活动与情绪节拍（即时反应、内心独白、内心冲突不删不减），"
            "压缩对象优先是环境渲染与重复描写，不是人物内心"
        ]
        return focused

    def _style_plan(self, review: dict) -> dict | None:
        """P2b 文风治理：cliche_hits 超标，或高叙述密度且沉浸感不足 → 定向文风评审。

        触发条件取自 Editor 文风诊断的确定性字段（V2.7 只诊断留痕，这里补上低成本闭环）。
        """
        style = self.config.get("style", {})
        try:
            max_cliche = int(style.get("max_cliche_hits", 3) or 3)
            floor = float(style.get("high_density_immersion_floor", 60) or 60)
        except (TypeError, ValueError):
            max_cliche, floor = 3, 60.0
        cliches = list(review.get("cliche_hits") or [])
        problems: list[str] = []
        suggestions: list[str] = []
        if len(cliches) >= max_cliche:
            frags = "、".join(str(c) for c in cliches[:5])
            problems.append(
                f"[文风治理] 陈词滥调命中 {len(cliches)} 处（阈值 {max_cliche}）：{frags}"
            )
            suggestions.append(
                "逐条改写命中句子：换成具体动作、感官细节或人物特异反应，只换名词不算改写"
            )
        if review.get("narration_density") == "high":
            try:
                immersion = float(review.get("immersion_score"))
            except (TypeError, ValueError):
                immersion = None  # Editor 未输出 → 不构成触发信号（保守）
            if immersion is not None and immersion < floor:
                problems.append(
                    f"[文风治理] 叙述密度 high 且沉浸感 {immersion:.0f} 低于 {floor:.0f}："
                    "大段旁白在总结剧情，而不是把剧情演出来"
                )
                suggestions.append(
                    "把概述性段落改写为现场场景（对白+动作+感官），删除解释性旁白"
                )
        if review.get("psych_depth") == "low":
            # V2.9：心理在场缺失（"文字冰冷"的确定性信号）。Editor 稀缺输出该字段
            # 之外的取值（None/未知值）一律不触发，保守兼容旧评审。
            problems.append(
                "[文风治理] 心理在场不足（psych_depth=low）：全章只有外部动作与事件罗列，"
                "视点人物缺少即时心理反应、内心独白或内心冲突，文字冰冷"
            )
            suggestions.append(
                "在不改动剧情与视角纪律的前提下，为重点场景补写人物心理层"
                "（事件当口的即时反应、短句内心独白、两个念头打架的内心冲突），"
                "与既有动作描写咬合，禁止直接命名情绪成片出现"
            )
        if not problems:
            return None
        focused = dict(review)
        focused["problems"] = problems
        focused["revision_suggestions"] = suggestions
        return focused

    def _run_targeted_pass(self, chapter_id: int, label: str, focused: dict,
                           review: dict, versions: dict, reviews: dict) -> tuple[dict, bool]:
        """执行一次定向重写：重写 → 重评审 → 变差即回退。返回 (当前评审, 是否采纳)。"""
        content = self.agents["writer"].rewrite(chapter_id, focused)
        versions[label] = content
        new_review = self.agents["editor"].run(
            chapter_id, content=content, version_label=label, compare_with=review
        )
        reviews[label] = new_review
        if self._rewrite_worse(review, new_review):
            return review, False  # 变差：保留上一版本
        # 采纳的版本写回库内，后续重写以它为基线（writer.rewrite 读取库内正文）
        self.db.execute(
            "UPDATE chapters SET content = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (content, chapter_id),
        )
        self.db.commit()
        return new_review, True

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

    # ---- 拆章 pass（V2.10：超字数上限 → 拆为上下两个小章）----

    SPLIT_MARKER = "---SPLIT---"

    def _split_plan(self, card: dict, review: dict) -> dict | None:
        """V2.10 拆章规则：终版仍超 max_words × hard_over_ratio → 拆为上下两个小章。

        与 _compress_plan 同一套算术，但定位是"压缩之后的升级手段"：
        压缩能解决的不拆；拆分保剧情连贯，优先于二次压缩。
        writing.split_on_over=false 时整体停用（保守兼容旧配置）。
        """
        writing = self.config.get("writing", {})
        if not writing.get("split_on_over", True):
            return None
        max_words = card.get("max_words") or writing.get("max_words", 3500)
        try:
            ratio = float(writing.get("hard_over_ratio", 1.15) or 1.15)
            word_count = int(review.get("word_count") or 0)
        except (TypeError, ValueError):
            return None
        if word_count <= max_words * ratio:
            return None
        over_pct = round(word_count / max_words * 100 - 100)
        focused = dict(review)
        focused["problems"] = [
            f"[篇幅拆章] 当前 {word_count} 字，超出上限 {max_words} 字 {over_pct}%"
            f"（硬阈值 {round(ratio * 100)}%），压缩后仍超标："
            "单章内继续删减会伤害剧情完整性"
        ]
        focused["revision_suggestions"] = [
            f"把本章拆为（上）（下）两个小章，每个小章不超过 {max_words} 字："
            "切分点选剧情自然断点（场景转换、行动暂歇、悬念落地前），只拆不改——"
            "保留全部剧情节拍、人物、伏笔与心理活动，允许在断点处增写少量衔接句；"
            "上半章以悬念或未落地的动作收尾，下半章开头直接承接，不做前情回顾"
        ]
        return focused

    def _split_parts(self, content: str, card: dict) -> tuple[str, str] | None:
        """校验拆分输出并切成两半：分界标记恰一个、两侧非空、各自不超硬上限、体量均衡。

        任一条件不满足返回 None（整体回退，保留单章版本），绝不落一个坏拆分。
        """
        lines = content.splitlines()
        idxs = [i for i, line in enumerate(lines) if line.strip() == self.SPLIT_MARKER]
        if len(idxs) != 1:
            return None
        part_a = "\n".join(lines[: idxs[0]]).strip()
        part_b = "\n".join(lines[idxs[0] + 1:]).strip()
        if not part_a or not part_b:
            return None
        writing = self.config.get("writing", {})
        max_words = card.get("max_words") or writing.get("max_words", 3500)
        try:
            ratio = float(writing.get("hard_over_ratio", 1.15) or 1.15)
        except (TypeError, ValueError):
            ratio = 1.15
        limit = max_words * ratio
        counts = (self.agents["editor"].count_words(part_a),
                  self.agents["editor"].count_words(part_b))
        if max(counts) > limit:
            return None
        if min(counts) < max(counts) * 0.5:  # 两侧失衡（一侧过薄）→ 拆分无意义
            return None
        return part_a, part_b

    def _run_split_pass(self, chapter_id: int, card: dict, review: dict,
                        versions: dict, reviews: dict) -> dict | None:
        """执行一次拆章：拆分 → 校验 → Editor 复审合并文本 → 变差即回退 → 落库拆分。"""
        plan = self._split_plan(card, review)
        content = self.agents["writer"].split(chapter_id, plan)
        parts = self._split_parts(content, card)
        if parts is None:
            return None  # 分界标记无效或两侧失衡：放弃拆分，保留单章版本
        part_a, part_b = parts
        combined = part_a + "\n\n" + part_b
        versions["split_1"] = combined
        new_review = self.agents["editor"].run(
            chapter_id, content=combined, version_label="split_1", compare_with=review
        )
        reviews["split_1"] = new_review
        if self._rewrite_worse(review, new_review):
            return None  # 拆分变差：保留上一版本（整体回退）
        extra = self._apply_split(chapter_id, part_a, part_b)
        versions["split_1"] = part_a  # 父章只保留上半章
        return {"review": new_review, "extra_chapter": extra}

    def _apply_split(self, chapter_id: int, part_a: str, part_b: str) -> dict:
        """拆分落库：父章改为（上）保留上半章，后续章号整体后移，新增（下）行。"""
        row = self.db.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        book_id, volume = row["book_id"], row["volume_no"]
        base_no = row["chapter_no"]
        base_title = row["title"] or f"第 {base_no} 章"
        # base_no+1 被占用时，后续章节从大到小依次 +1 腾位
        max_no = self.db.execute(
            "SELECT MAX(chapter_no) AS m FROM chapters WHERE book_id = ?", (book_id,)
        ).fetchone()["m"] or base_no
        for no in range(max_no, base_no, -1):
            self.db.execute(
                "UPDATE chapters SET chapter_no = ? WHERE book_id = ? AND chapter_no = ?",
                (no + 1, book_id, no),
            )
        self.db.execute(
            "UPDATE chapters SET content = ?, title = ?, "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (part_a, f"{base_title}（上）", chapter_id),
        )
        cur = self.db.execute(
            "INSERT INTO chapters (book_id, volume_no, chapter_no, title, chapter_card, "
            "content, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (book_id, volume, base_no + 1, f"{base_title}（下）",
             row["chapter_card"], part_b, row["status"]),
        )
        self.db.commit()
        return {"chapter_id": cur.lastrowid, "chapter_no": base_no + 1,
                "title": f"{base_title}（下）"}

    def check_consistency_multi(self, book_id: int, chapter_ids: list[int]) -> dict:
        """一致性检查（多正文支持，V2.10 拆章）：逐部分检查，书籍阶段只推进一次。

        任一部分未通过 → 回退 EDITING。返回结构与单章检查一致
        （passed / score 取各部分最差 / hard_conflicts 合并），parts 保留逐部分完整结果。
        """
        self._require_stage(book_id, Stage.EDITING)
        results = {cid: self.agents["consistency"].run(cid) for cid in chapter_ids}
        self.pipeline.advance(book_id)  # -> CONSISTENCY_CHECK
        passed = all(r["passed"] for r in results.values())
        if not passed:
            self.pipeline.fallback(book_id)
        hard: list[dict] = []
        scores: list[float] = []
        for r in results.values():
            hard.extend(r.get("hard_conflicts") or [])
            try:
                scores.append(float(r.get("score") or 0))
            except (TypeError, ValueError):
                pass
        return {
            "passed": passed,
            "score": min(scores) if scores else 0,
            "hard_conflicts": hard,
            "parts": results,
        }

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
        self._reject_outline_conflict(chapter_id, content)
        self.pipeline.advance(book_id)  # OUTLINED -> WRITING
        edit = self.edit_chapter(chapter_id)  # WRITING -> EDITING
        # 拆章支持（V2.10）：拆分后上下两部分分别过一致性/记忆/新鲜度
        part_ids = [chapter_id]
        split_extra = edit.get("split_extra_chapter")
        if split_extra:
            part_ids.append(split_extra["chapter_id"])
        consistency = self.check_consistency_multi(book_id, part_ids)
        memory = self.agents["editor"].remember(chapter_id)
        novelty = self.agents["editor"].check_novelty(chapter_id)
        split_parts = None
        if split_extra:
            split_parts = [{
                "chapter_id": split_extra["chapter_id"],
                "chapter_no": split_extra["chapter_no"],
                "title": split_extra["title"],
                "memory": self.agents["editor"].remember(split_extra["chapter_id"]),
                "novelty": self.agents["editor"].check_novelty(split_extra["chapter_id"]),
            }]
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
            "split_extra_chapter": split_extra,
            "split_parts": split_parts,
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
