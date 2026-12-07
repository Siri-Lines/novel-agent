"""重复模式跨章追踪（V2.8 P0：Novelty → Outline 反馈闭环）。

解决 Book #9 暴露的"检测层报警但无治理链路"：Novelty 连续三章抓出同一组
过度模式（尸检推断电击/老周酒桌/林薇门口提示），结构相似度 58→65 爬升，
do_not_repeat 注入未能阻止复刻。

本模块从 reviews（agent='novelty'）提取连续多章被标记的过度模式：
- persistent_patterns：最近一章的 overused_patterns 中，向前连续命中
  （规范化包含匹配，容忍 LLM 措辞差异）≥ min_streak 章的模式
- 消费方 1（OutlineAgent）：streak ≥ 2 → 硬性注入下一章章卡生成指令
- 消费方 2（CardGateAgent）：streak ≥ 2 的模式若在新章卡中再次出现
  （措辞复现=确定性证据，交给代码；同构复用=交给 LLM 判断）→
  warning 升级为 hard error（连续 3 章复刻路径）

零 LLM：纯 SQL + 字符串匹配。
"""
from __future__ import annotations

import json
import re

_CLEAN_RE = re.compile(r"[\s，。！？、；：·—\-《》【】\[\]()（）\"'‘’“”]+")


def _norm(text: str) -> str:
    return _CLEAN_RE.sub("", str(text or "")).lower()


def _same_pattern(a: str, b: str) -> bool:
    """两章各自标记的模式是否指向同一事物：规范化后任一方向包含。"""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na in nb or nb in na


def _novelty_chapters(db, book_id: int, before_chapter_no: int,
                      max_lookback: int) -> list[tuple[int, list[str]]]:
    """取 before_chapter_no 之前各章的 Novelty overused_patterns，按章号倒序。"""
    rows = db.execute(
        "SELECT c.chapter_no, r.issues FROM reviews r JOIN chapters c ON r.chapter_id = c.id "
        "WHERE r.book_id = ? AND r.agent = 'novelty' AND c.chapter_no < ? "
        "ORDER BY c.chapter_no DESC",
        (book_id, before_chapter_no),
    ).fetchall()
    out = []
    for r in rows:
        try:
            patterns = [str(p) for p in (json.loads(r["issues"]) or {}).get("overused_patterns") or []
                        if str(p).strip()]
        except (TypeError, ValueError):
            continue
        out.append((r["chapter_no"], patterns))
        if len(out) >= max_lookback:
            break
    return out


def persistent_patterns(db, book_id: int, before_chapter_no: int,
                        min_streak: int = 2, max_lookback: int = 5) -> list[dict]:
    """找出连续 min_streak 章以上被标记的过度模式。

    返回 [{"pattern": 原文, "streak": 连续章数, "chapters": [章号]}]，
    按 streak 降序（治理优先级）。无数据或不足 streak 返回空列表。
    """
    chapters = _novelty_chapters(db, book_id, before_chapter_no, max_lookback)
    if not chapters:
        return []
    latest_no, latest_patterns = chapters[0]
    result = []
    for pattern in latest_patterns:
        streak, hit_chapters = 1, [latest_no]
        for chapter_no, patterns in chapters[1:]:
            if any(_same_pattern(pattern, q) for q in patterns):
                streak += 1
                hit_chapters.append(chapter_no)
            else:
                break
        if streak >= min_streak:
            result.append({"pattern": pattern, "streak": streak,
                           "chapters": sorted(hit_chapters)})
    result.sort(key=lambda d: -d["streak"])
    return result


def directives_text(patterns: list[dict]) -> str:
    """把连续过度模式渲染为注入 Outline 的硬性治理指令文本。"""
    if not patterns:
        return "（无——近章无连续过度模式）"
    lines = ["以下模式已连续多章被 Novelty 标记为过度使用，本章章卡必须彻底规避"
             "（更换叙事功能，不是换措辞）："]
    for d in patterns:
        lines.append(f"- 「{d['pattern']}」（连续 {d['streak']} 章：第 "
                     f"{','.join(str(c) for c in d['chapters'])} 章）")
    lines.append("规避 = 改变该模式的叙事功能（场景承担的剧情作用/冲突类型/解决方式），"
                 "仅替换名词或调整顺序不算规避。")
    return "\n".join(lines)


def escalation_text(patterns: list[dict]) -> str:
    """把连续过度模式渲染为注入 Card Gate 的升级判定上下文。"""
    if not patterns:
        return "（无——近章无连续过度模式）"
    lines = ["以下模式已连续多章被 Novelty 标记为过度使用（P0 升级路径）："]
    for d in patterns:
        lines.append(f"- 「{d['pattern']}」（连续 {d['streak']} 章：第 "
                     f"{','.join(str(c) for c in d['chapters'])} 章）")
    lines.append("判定规则：若本章章卡再次复用其中任一模式且无实质变奏"
                 "（叙事功能未变，只是换名词）→ hard_error，check=repetition_escalation；"
                 "若为有效变奏（叙事功能已改变）→ warning，并在 engine_note 说明变奏点。")
    return "\n".join(lines)


def pattern_in_card(pattern: str, card: dict) -> bool:
    """确定性复现检测：模式原文（规范化后）出现在章卡任一字段文本中。"""
    needle = _norm(pattern)
    if not needle:
        return False

    def _flat(value) -> str:
        if isinstance(value, (list, tuple)):
            return " ".join(_flat(v) for v in value)
        if isinstance(value, dict):
            return " ".join(_flat(v) for v in value.values())
        return str(value or "")

    return needle in _norm(_flat(card))
