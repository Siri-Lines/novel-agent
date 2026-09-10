"""EditorAgent：商业网文编辑 + 剧情编辑 + AI 味检测器。

输出：8 项结构化评分 + 信息过载/突兀专有名词/核心事件/下一章动力/篇幅判定，
以及 Narrative Progression 诊断字段（状态/关系/知识/不可逆后果/推进分/chapter_function/power_dependency，V2.3 P2）。
重写稿评审时额外输出 rewrite_effective 等对比字段（compare_with 提供上一版评审）。
每次评审（含重写稿）都写入 reviews 表（agent='editor'）。只读 Story Bible。
"""
import json

from core.story_bible import load_story_bible

from .base import BaseAgent


class EditorAgent(BaseAgent):
    name = "editor"

    def run(self, chapter_id: int, content: str | None = None,
            version_label: str = "original", compare_with: dict | None = None) -> dict:
        chapter = self.get_chapter(chapter_id)
        content = content if content is not None else chapter["content"]
        if not content:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        bible = load_story_bible(self.db, chapter["book_id"])
        card = json.loads(chapter["chapter_card"])

        writing = self.config.get("writing", {})
        min_words = writing.get("min_words", 2500)
        max_words = writing.get("max_words", 3500)

        word_count = self.count_words(content)
        if word_count < min_words:
            length_status = "UNDER_TARGET"
        elif word_count > max_words:
            length_status = "OVER_TARGET"
        else:
            length_status = "NORMAL"

        review = self.llm.chat_json(self.messages(
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            content=content,
            word_count=word_count,
            length_status=length_status,
            previous_review=json.dumps(compare_with, ensure_ascii=False) if compare_with else "无",
        ))
        review["word_count"] = word_count
        review["length_status"] = length_status
        review.setdefault("length_verdict", length_status)
        review["version"] = version_label
        if compare_with:
            review.setdefault("rewrite_effective", False)
            review.setdefault("improved_points", [])
            review.setdefault("remaining_problems", [])
            review.setdefault("new_problems_introduced", [])
            review.setdefault("should_accept", True)
        # Narrative Progression 诊断字段（V2.3 P2）：缺失时保守兜底，不参与 need_rewrite
        review.setdefault("state_changes", [])
        review.setdefault("relationship_changes", [])
        review.setdefault("knowledge_changes",
                          {"protagonist": [], "reader": [], "other_characters": []})
        review.setdefault("irreversible_consequences", [])
        review.setdefault("narrative_progression_score", 0)
        review.setdefault("story_state_advanced", False)
        review.setdefault("story_state_advance_reason", "LLM 未输出该字段")
        review.setdefault("chapter_function", {"primary": "", "secondary": ""})
        review.setdefault("power_dependency", "none")

        summary = (
            f"[{version_label}] 总分 {review.get('overall_score')}，AI味 {review.get('ai_flavor_score')}，"
            f"钩子 {review.get('hook_score')}，追读 {review.get('next_chapter_pull_score')}，"
            f"{word_count} 字（{review['length_verdict']}）"
        )
        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (chapter["book_id"], chapter_id, self.name, review.get("overall_score"),
             json.dumps(review, ensure_ascii=False), summary),
        )
        self.db.commit()
        return review

    def remember(self, chapter_id: int) -> dict:
        """生成结构化 Chapter Memory（连续性笔记），写入 reviews 表（agent='memory'）。

        ability_state.emotions_lost 与 do_not_repeat 是后续章节的硬约束来源。
        """
        chapter = self.get_chapter(chapter_id)
        if not chapter["content"]:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        bible = load_story_bible(self.db, chapter["book_id"])
        card = json.loads(chapter["chapter_card"])

        memory = self.llm.chat_json(self.messages_from(
            system_key="memory_system", user_key="memory_user",
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            content=chapter["content"],
            chapter_no=chapter["chapter_no"],
            previous_memory=self.memory_context(chapter["book_id"], chapter["chapter_no"]),
        ))
        memory["chapter_number"] = chapter["chapter_no"]  # 以数据库为准
        ability = memory.get("ability_state")
        if not isinstance(ability, dict):
            ability = memory["ability_state"] = {}
        for k in ("current_abilities", "locked_abilities", "ability_limits", "next_unlock_conditions"):
            ability.setdefault(k, [])
        rep = memory.setdefault("repetition_memory", {})
        if not isinstance(rep, dict):
            rep = memory["repetition_memory"] = {}
        for k in ("recurring_elements", "recent_story_patterns",
                  "repeated_elements_with_new_meaning", "overused_patterns"):
            rep.setdefault(k, [])
        memory.setdefault("foreshadowing_execution", [])
        np_ = memory.setdefault("narrative_progression", {})
        if not isinstance(np_, dict):
            np_ = memory["narrative_progression"] = {}
        np_.setdefault("chapter_function", {"primary": "", "secondary": ""})
        np_.setdefault("state_changes", [])
        np_.setdefault("relationship_changes", [])
        np_.setdefault("knowledge_changes",
                       {"protagonist": [], "reader": [], "other_characters": []})
        np_.setdefault("irreversible_consequences", [])
        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, 'memory', NULL, ?, ?)",
            (chapter["book_id"], chapter_id,
             json.dumps(memory, ensure_ascii=False),
             f"第 {chapter['chapter_no']} 章记忆（人物状态/能力代价/伏笔/禁重复）"),
        )
        self.db.commit()
        return memory

    def check_novelty(self, chapter_id: int) -> dict:
        """新鲜度检查：对比此前各章记忆，判断本章是否真的推进了故事。写入 reviews（agent='novelty'）。"""
        chapter = self.get_chapter(chapter_id)
        if not chapter["content"]:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        card = json.loads(chapter["chapter_card"])

        result = self.llm.chat_json(self.messages_from(
            system_key="novelty_system", user_key="novelty_user",
            card=json.dumps(card, ensure_ascii=False),
            content=chapter["content"],
            previous_memory=self.memory_context(chapter["book_id"], chapter["chapter_no"]),
        ))
        result.setdefault("novelty_score", 0)
        result.setdefault("recurring_elements", [])
        result.setdefault("acceptable_repetition", [])
        result.setdefault("overused_patterns", [])
        result.setdefault("structural_similarity", 0)
        result.setdefault("repetition_risk", "low")
        result.setdefault("new_story_value", [])
        engine = result.setdefault("chapter_engine", {})
        if not isinstance(engine, dict):
            engine = result["chapter_engine"] = {}
        engine.setdefault("engine_type", "")
        engine.setdefault("beats", [])
        engine.setdefault("structural_similarity_to_recent", 0)
        engine.setdefault("repeated_resolution_method", "")
        engine.setdefault("risk", "low")
        score = result.get("novelty_score")
        risk = result.get("repetition_risk")
        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, 'novelty', ?, ?, ?)",
            (chapter["book_id"], chapter_id, score,
             json.dumps(result, ensure_ascii=False),
             f"新鲜度 {score}，重复风险 {risk}，发动机 {engine.get('engine_type')}"),
        )
        self.db.commit()
        return result
