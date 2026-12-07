"""CardGateAgent：章卡质检（V2.3 第一阶段核心）。

位置：OutlineAgent 之后、WriterAgent 之前。拦截逻辑上未经授权的章卡设计，
避免 Writer 忠实执行坏章卡、直到 Consistency 才发现问题。

成本控制：结构化规则检查（零 token）+ 一次轻量 LLM 判断（小 max_tokens），
远低于一次 Writer 调用。每次检查写入 reviews 表（agent='card_gate'）留痕。

passed 只由 hard_errors 决定；发动机重复/Hook 同构等一律走 warning/feedback，
不做创作警察。
"""
import json

from core.repetition import escalation_text, pattern_in_card, persistent_patterns
from core.story_bible import load_story_bible, pick
from core.timeline import load_prev_card, validate_timeline

from .base import BaseAgent

# 章卡声称"无新增能力"时，其他字段出现以下措辞视为自我矛盾（V2.3 拦截清单）
NO_NEW_POWER_MARKERS = (
    "没有新增", "无新增", "无变化", "不新增", "无新能力", "没有新能力", "无新",
)
NEW_EXTENSION_PATTERNS = (
    "新的感知", "新感知", "新的具现", "新具现", "新的外部反应",
    "新的道具功能", "新能力", "新增能力", "能力扩展", "新的功能",
)

TIME_FIELDS = ("time_anchor", "previous_chapter_time", "chapter_time_span")

# 自相矛盾扫描时不参与：chapter_no 是数字，max_words 是数字，时间字段为纯锚点
_EXTENSION_SCAN_FIELDS = (
    "title", "reader_goal", "opening_hook", "protagonist_goal",
    "protagonist_emotion", "opponent_goal", "core_conflict", "main_event",
    "information_revealed", "information_hidden", "emotional_curve", "payoff",
    "foreshadowing_added", "next_chapter_question",
)


def _flatten_text(value) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten_text(v) for v in value)
    if isinstance(value, dict):
        return " ".join(_flatten_text(v) for v in value.values())
    return str(value or "")


def _no_new_power_claimed(pcs) -> bool:
    if pcs is None:
        return True
    if isinstance(pcs, (list, dict)):
        return False  # 结构化授权，交给 LLM 检查完整性
    text = str(pcs).strip()
    if not text or text == "无":
        return True
    return any(marker in text for marker in NO_NEW_POWER_MARKERS)


def _error(check: str, description: str, evidence: str = "", fix_hint: str = "") -> dict:
    return {"check": check, "description": description,
            "evidence": evidence, "fix_hint": fix_hint}


class CardGateAgent(BaseAgent):
    name = "card_gate"

    def structural_check(self, bible: dict, card: dict,
                         prev_card: dict | None = None) -> dict:
        """确定性规则检查（零 token）：时间字段完整性、时间坐标算术（V2.7 策略1）、
        能力扩展自相矛盾、Bible 成员校验。"""
        hard_errors, warnings = [], []

        for key in TIME_FIELDS:
            if not str(card.get(key) or "").strip():
                hard_errors.append(_error(
                    "time_contradiction",
                    f"Chapter Card 缺少时间锚点字段 {key}（V2.3 要求三字段齐全）",
                    evidence=f"{key} 为空",
                    fix_hint=f"补写 {key}，并与上一章时间衔接",
                ))

        # 时间坐标算术校验（V2.7 策略1）：倒流/非数值/非正时长 → hard error
        hard_errors.extend(validate_timeline(prev_card, card))

        pcs = card.get("power_system_change")
        if _no_new_power_claimed(pcs):
            hits = []
            for field in _EXTENSION_SCAN_FIELDS:
                text = _flatten_text(card.get(field))
                for pattern in NEW_EXTENSION_PATTERNS:
                    if pattern in text:
                        hits.append(f"{field}: {pattern}")
            if hits:
                hard_errors.append(_error(
                    "internal_contradiction",
                    "章卡声称没有新增能力，却设计了未经授权的能力/机制扩展",
                    evidence="；".join(hits),
                    fix_hint="要么删除扩展描述、只使用既有能力；要么在 power_system_change 中完整授权（原因/条件/代价/时限/后续限制）",
                ))

        for key, label in (("characters", "人物"), ("locations", "地点")):
            known = {
                str(pick(item, "name")).strip()
                for item in (bible.get(key) or [])
                if str(pick(item, "name")).strip()
            }
            for name in card.get(key) or []:
                if str(name).strip() and str(name).strip() not in known:
                    warnings.append(_error(
                        "continuity",
                        f"章卡出场{label}「{name}」不在 Story Bible 中",
                        evidence=f"{key}: {name}",
                        fix_hint=f"确认为新{label}时写入 Story Bible 后再用；否则改回 Bible 已有{label}",
                    ))

        return {"hard_errors": hard_errors, "warnings": warnings}

    def recent_novelty(self, book_id: int, chapter_no: int) -> str:
        """聚合此前各章 Novelty 数据（发动机/结构相似度/过度模式），供发动机反馈检查。"""
        rows = self.db.execute(
            "SELECT c.chapter_no, r.issues FROM reviews r JOIN chapters c ON r.chapter_id = c.id "
            "WHERE r.book_id = ? AND r.agent = 'novelty' AND c.chapter_no < ? "
            "ORDER BY c.chapter_no",
            (book_id, chapter_no),
        ).fetchall()
        if not rows:
            return "（无，本章为第一章或此前无 Novelty 数据）"
        out = []
        for r in rows:
            d = json.loads(r["issues"])
            out.append({
                "chapter_no": r["chapter_no"],
                "novelty_score": d.get("novelty_score"),
                "repetition_risk": d.get("repetition_risk"),
                "structural_similarity": d.get("structural_similarity"),
                "chapter_engine": d.get("chapter_engine"),
                "overused_patterns": d.get("overused_patterns"),
            })
        return json.dumps(out, ensure_ascii=False)

    def repetition_escalation_check(self, book_id: int, chapter_no: int, card: dict) -> dict:
        """P0 升级路径：连续 ≥2 章标记的过度模式在新章卡中确定性复现 → hard error。

        措辞复现（模式原文出现在章卡字段）由代码判定，LLM 无权推翻；
        同构复用（措辞变了但叙事功能没变）由 LLM 按 escalation 上下文判断
        （prompt 注入，check=repetition_escalation）。连续 3 章复刻自此
        从 warning 升级为 hard，进入既有的 Gate 反馈重试闭环。
        """
        persistent = persistent_patterns(self.db, book_id, chapter_no, min_streak=2)
        hard_errors = []
        for d in persistent:
            if pattern_in_card(d["pattern"], card):
                hard_errors.append(_error(
                    "repetition_escalation",
                    (f"过度模式「{d['pattern']}」已连续 {d['streak']} 章被标记"
                     f"（第 {','.join(str(c) for c in d['chapters'])} 章），"
                     f"本章章卡再次原样复用"),
                    evidence=f"章卡字段中出现「{d['pattern']}」",
                    fix_hint=("更换该模式的叙事功能（场景作用/冲突类型/解决方式），"
                              "仅替换名词不算规避"),
                ))
        return {"persistent_patterns": persistent, "hard_errors": hard_errors}

    def run(self, book_id: int, chapter_id: int, card: dict, attempt: int = 1) -> dict:
        chapter_no = card.get("chapter_no") or 1
        bible = load_story_bible(self.db, book_id)

        prev_row = self.db.execute(
            "SELECT chapter_card FROM chapters WHERE book_id = ? AND chapter_no = ?",
            (book_id, chapter_no - 1),
        ).fetchone()
        previous_card = prev_row["chapter_card"] if prev_row else "（无，本章为第一章）"
        prev_card_dict = load_prev_card(self.db, book_id, chapter_no)

        structural = self.structural_check(bible, card, prev_card=prev_card_dict)
        # P0 升级路径：连续过度模式的确定性复现检查 + LLM 升级判定上下文注入
        escalation = self.repetition_escalation_check(book_id, chapter_no, card)

        gate_cfg = self.config.get("card_gate", {})
        result = self.llm.chat_json(self.messages(
            chapter_no=chapter_no,
            bible=json.dumps(bible, ensure_ascii=False),
            memory=self.memory_context(book_id, chapter_no),
            recent_novelty=self.recent_novelty(book_id, chapter_no),
            previous_card=previous_card,
            card=json.dumps(card, ensure_ascii=False),
            structural_findings=json.dumps(structural, ensure_ascii=False),
            persistent_patterns=escalation_text(escalation["persistent_patterns"]),
        ), temperature=gate_cfg.get("temperature", 0.2),
            max_tokens=gate_cfg.get("max_tokens", 1500))

        # 合并结构化结果：代码判定是最终结论的一部分，LLM 无权推翻
        hard_errors = (list(structural["hard_errors"])
                       + escalation["hard_errors"]
                       + list(result.get("hard_errors") or []))
        warnings = list(structural["warnings"]) + list(result.get("warnings") or [])
        result["hard_errors"] = hard_errors
        result["warnings"] = warnings
        result.setdefault("suggestions", [])
        result.setdefault("feedback_for_outline", [])
        result.setdefault("repetition_risk", "low")
        result.setdefault("engine_note", "")
        # P0 留痕：本次参与升级判定的连续过度模式
        result["persistent_patterns"] = [
            {"pattern": d["pattern"], "streak": d["streak"], "chapters": d["chapters"]}
            for d in escalation["persistent_patterns"]
        ]
        result["passed"] = not hard_errors
        result["retry_required"] = not result["passed"]
        result["attempt"] = attempt

        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, 'card_gate', ?, ?, ?)",
            (book_id, chapter_id, 100 if result["passed"] else 0,
             json.dumps(result, ensure_ascii=False),
             f"Card Gate {'通过' if result['passed'] else '未通过'}（第 {attempt} 次，"
             f"硬错误 {len(hard_errors)} 个，警告 {len(warnings)} 个）"),
        )
        self.db.commit()
        return result
