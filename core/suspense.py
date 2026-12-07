"""悬念账本（V2.11：承诺—推进—兑现 跨章追踪）。

解决"无限挖坑"无治理的问题：Chapter Memory 每章记录 unresolved_questions，
但没有任何机制回答"这个悬念已经拖了多少章、是否该兑现"。
本模块从 reviews（agent='memory'）提取未解决悬念的跨章存续轨迹：

- suspense_ledger：最近一章记忆中的每个悬念，向前追踪连续存续章数
  （规范化包含匹配，容忍 LLM 措辞差异，与 core.repetition 同源）
- 消费方 1（OutlineAgent）：注入【悬念账本】——连续 stall_threshold 章以上
  未推进的悬念标注为"必须推进或兑现"
- 消费方 2（EditorAgent）：注入评审上下文，输出 suspense_progress 诊断
  （advanced / stalled / paid_off），只留痕不参与 need_rewrite

零 LLM：纯 SQL + 字符串匹配（与 core.repetition 同一模式）。
注意：悬念在某章"被推进/兑现"的信号是该章记忆不再列出它
（memory prompt 要求已兑现悬念移出 unresolved_questions），
因此 age = 该悬念连续在列的章数，即"连续未了结"的章数。
"""
from __future__ import annotations

import json

from core.repetition import _same_pattern

DEFAULT_STALL_THRESHOLD = 4   # 连续在列 ≥4 章（约 1.2 万字）视为拖延
DEFAULT_MAX_LOOKBACK = 15      # 最多回看章数（控制查询成本）


def _memory_questions(issues_json: str) -> list[str]:
    """解析一章记忆的 unresolved_questions，过滤空串。"""
    try:
        data = json.loads(issues_json)
        raw = data.get("unresolved_questions") or []
    except (TypeError, ValueError):
        return []
    return [str(q) for q in raw if str(q).strip()]


def _memory_chapters(db, book_id: int, before_chapter_no: int,
                     max_lookback: int) -> list[tuple[int, list[str]]]:
    """取 before_chapter_no 之前各章记忆的悬念列表，按章号倒序。"""
    rows = db.execute(
        "SELECT c.chapter_no, r.issues FROM reviews r JOIN chapters c ON r.chapter_id = c.id "
        "WHERE r.book_id = ? AND r.agent = 'memory' AND c.chapter_no < ? "
        "ORDER BY c.chapter_no DESC",
        (book_id, before_chapter_no),
    ).fetchall()
    out = []
    for r in rows:
        out.append((r["chapter_no"], _memory_questions(r["issues"])))
        if len(out) >= max_lookback:
            break
    return out


def suspense_ledger(db, book_id: int, before_chapter_no: int,
                    max_lookback: int = DEFAULT_MAX_LOOKBACK) -> list[dict]:
    """构建悬念账本：最近一章在列的悬念及其连续存续轨迹。

    返回 [{"question": 原文, "first_chapter": 首次在列章号,
           "last_chapter": 最近在列章号, "age": 连续在列章数}]，
    按 age 降序（治理优先级）。无记忆数据返回空列表。
    age = 1 表示最近一章新出现（或刚被重新提出）的悬念。
    """
    chapters = _memory_chapters(db, book_id, before_chapter_no, max_lookback)
    if not chapters:
        return []
    latest_no, latest_questions = chapters[0]
    result = []
    for question in latest_questions:
        age, hit_chapters = 1, [latest_no]
        for chapter_no, questions in chapters[1:]:
            if any(_same_pattern(question, q) for q in questions):
                age += 1
                hit_chapters.append(chapter_no)
            else:
                break
        result.append({
            "question": question,
            "first_chapter": min(hit_chapters),
            "last_chapter": latest_no,
            "age": age,
        })
    result.sort(key=lambda d: -d["age"])
    return result


def ledger_text(ledger: list[dict],
                stall_threshold: int = DEFAULT_STALL_THRESHOLD) -> str:
    """把悬念账本渲染为注入 Prompt 的文本（Outline / Editor 共用）。

    拖延标注只描述事实（连续在列章数），不预设修法——
    推进（给新信息）或兑现（给阶段性答案）由大纲师按剧情决定。
    """
    if not ledger:
        return "（无——本章为第一章或此前各章记忆无未解决悬念）"
    lines = ["当前未解决悬念（每章记忆的 unresolved_questions 跨章追踪）："]
    for d in ledger:
        marker = ""
        if d["age"] >= stall_threshold:
            marker = (f"——已连续 {d['age']} 章未了结（第 {d['first_chapter']} 章提出），"
                      "本章必须推进（给出新信息）或兑现（给阶段性答案），"
                      "或在大纲中明确记录为什么必须继续延后")
        lines.append(f"- 「{d['question']}」（连续 {d['age']} 章，"
                     f"第 {d['first_chapter']}~{d['last_chapter']} 章在列）{marker}")
    lines.append("悬念纪律：每兑现一个旧悬念，才适合开一个同量级的新悬念；"
                 "禁止只挖坑不填坑。")
    return "\n".join(lines)
