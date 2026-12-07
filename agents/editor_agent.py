"""EditorAgent：商业网文编辑 + 剧情编辑 + AI 味检测器 + 章卡执行合规检查器（V2.4）。

输出：8 项结构化评分 + 信息过载/突兀专有名词/核心事件/下一章动力/篇幅判定，
以及 Narrative Progression 诊断字段（状态/关系/知识/不可逆后果/推进分/chapter_function/power_dependency，V2.3 P2）。
重写稿评审时额外输出 rewrite_effective 等对比字段（compare_with 提供上一版评审）。
每次评审（含重写稿）都写入 reviews 表（agent='editor'）。只读 Story Bible。
"""
import json

from core.story_bible import load_story_bible
from core.suspense import ledger_text, suspense_ledger
from core.text_time import check_text_time

from .base import BaseAgent
from .card_gate import NEW_EXTENSION_PATTERNS, _flatten_text, _no_new_power_claimed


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

        # 悬念账本（V2.11，零 token）：此前各章未解决悬念的跨章追踪，
        # 注入评审上下文供 suspense_progress / drop_risk 诊断
        ledger = suspense_ledger(self.db, chapter["book_id"], chapter["chapter_no"])

        review = self.llm.chat_json(self.messages(
            bible=json.dumps(bible, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            suspense_ledger=ledger_text(ledger),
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
        # 文风诊断字段（V2.7 策略2）：只诊断与留痕，不参与 need_rewrite 判定
        review.setdefault("immersion_score", None)
        review.setdefault("narration_density", "")
        review.setdefault("cliche_hits", [])
        review.setdefault("pov_violations", [])
        # 心理在场诊断（V2.9）：只诊断，"low" 由文风治理闭环消费
        review.setdefault("psych_depth", "")
        # 读者留存与悬念推进诊断（V2.11）：只诊断与留痕，不参与 need_rewrite
        review.setdefault("reader_retention",
                          {"why_continue": "", "drop_risk_point": "",
                           "strongest_suspense": ""})
        review.setdefault("suspense_progress", [])

        # 正文时间表述 vs 章卡坐标比对（V2.8 P1b，零 token）：
        # findings 留痕 + 注入 problems（定点重写可见），但不单独触发 need_rewrite
        time_check = check_text_time(content, card)
        review["time_expression_check"] = time_check
        if time_check.get("findings"):
            problems = review.setdefault("problems", [])
            if not isinstance(problems, list):
                problems = review["problems"] = []
            for f in time_check["findings"]:
                problems.append(f"[时间表述] {f['description']}（修法：{f['fix_hint']}）")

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
        # 场景状态（V2.11）：Plot State 的空间/时间锚点，防瞬移/时间断档
        scene = memory.setdefault("scene_state", {})
        if not isinstance(scene, dict):
            scene = memory["scene_state"] = {}
        for k in ("location", "time_point", "present_characters", "protagonist_condition"):
            scene.setdefault(k, "" if k in ("location", "time_point", "protagonist_condition") else [])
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

    @staticmethod
    def _compliance_structural_check(card: dict, content: str) -> dict:
        """确定性越权扫描（零 token）：卡声称无新增能力时，扫描正文中的能力扩展措辞。"""
        if not _no_new_power_claimed(card.get("power_system_change")):
            return {"unauthorized_expansions": []}
        text = _flatten_text(content)
        hits = []
        for pattern in NEW_EXTENSION_PATTERNS:
            idx = text.find(pattern)
            count = 0
            while idx != -1 and count < 3:
                snippet = text[max(0, idx - 15): idx + len(pattern) + 15]
                hits.append(f"正文: …{snippet}…")
                count += 1
                idx = text.find(pattern, idx + len(pattern))
        return {"unauthorized_expansions": hits}

    def check_card_compliance(self, chapter_id: int, content: str | None = None) -> dict:
        """Card Compliance（V2.4 Phase A）：正文是否忠实执行 Chapter Card。

        只留痕（reviews agent='card_compliance'），不阻断流程、不触发重写、
        不改变任何 Pipeline 决策。目标：先获得真实数据。
        """
        chapter = self.get_chapter(chapter_id)
        content = content if content is not None else chapter["content"]
        if not content:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        bible = load_story_bible(self.db, chapter["book_id"])
        card = json.loads(chapter["chapter_card"])

        structural = self._compliance_structural_check(card, content)

        cfg = self.config.get("card_compliance", {})
        result = self.llm.chat_json(self.messages_from(
            system_key="compliance_system", user_key="compliance_user",
            card=json.dumps(card, ensure_ascii=False),
            bible=json.dumps(bible, ensure_ascii=False),
            memory=self.memory_context(chapter["book_id"], chapter["chapter_no"]),
            structural_findings=json.dumps(structural, ensure_ascii=False),
            content=content,
        ), temperature=cfg.get("temperature", 0.2),
            max_tokens=cfg.get("max_tokens", 2000))

        assessment = result.get("hidden_info_assessment") or []
        for item in assessment:
            if isinstance(item, dict):
                item.setdefault("item", "")
                item.setdefault("reason", "")
        leaks = [{"item": i.get("item", ""), "reason": i.get("reason", "")}
                 for i in assessment if isinstance(i, dict) and i.get("status") == "leaked"]
        expansions = (list(structural["unauthorized_expansions"])
                      + list(result.get("unauthorized_expansions") or []))
        missing = list(result.get("missing_required_beats") or [])
        violations = (
            [{"type": "hidden_info_leak", **v} for v in leaks]
            + [{"type": "unauthorized_expansion", "description": v} for v in expansions]
            + [{"type": "missing_required_beat", "description": v} for v in missing]
        )
        payload = {
            "card_compliance": {
                "passed": not violations,
                "violations": violations,
                "hidden_info_leaks": leaks,
                "unauthorized_expansions": expansions,
                "missing_required_beats": missing,
            },
            "hidden_info_assessment": assessment,
        }
        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, 'card_compliance', ?, ?, ?)",
            (chapter["book_id"], chapter_id,
             100 if payload["card_compliance"]["passed"] else 0,
             json.dumps(payload, ensure_ascii=False),
             f"Card Compliance {'通过' if payload['card_compliance']['passed'] else '未通过'}"
             f"（泄露 {len(leaks)} / 越权 {len(expansions)} / 缺失节拍 {len(missing)}）"),
        )
        self.db.commit()
        return payload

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
