"""时间线代码化（V2.7 策略1）。

章卡携带结构化时间坐标（elapsed_days / duration_hours，存于 chapter_card JSON，
不触碰 story_bible——铁律 #2：只有 StoryAgent 写 Bible）。

本模块只做纯算术校验（零 token），由 Card Gate 的结构化预检调用：
- 字段缺失 / 非数值 → hard error（与 V2.3 时间字段缺失同级）
- 时长 <= 0 → hard error
- 本章开始坐标早于上一章结束坐标 → 时间倒流 hard error（带具体数字的最小冲突描述）

设计边界：不校验自然语言 time_anchor 文本（那是 LLM 的职责）；
间隔过大不报错（网文允许跳时间）；分钟级出入不归本层管。
"""
import json

EPS = 1e-6
TIME_COORD_KEYS = ("elapsed_days", "duration_hours")


def _to_number(value):
    """把 LLM 输出的时间数值安全转为 float；失败返回 None。"""
    if isinstance(value, bool):  # bool 是 int 子类，显式排除
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def time_coord(card: dict) -> tuple[float, float] | None:
    """读取章卡时间坐标；任一字段缺失或非数值返回 None。"""
    if not isinstance(card, dict):
        return None
    elapsed = _to_number(card.get("elapsed_days"))
    duration = _to_number(card.get("duration_hours"))
    if elapsed is None or duration is None:
        return None
    return elapsed, duration


def coord_text(card: dict) -> str:
    """上一章时间坐标的注入文本（供 Outline prompt 衔接与人工可读）。"""
    coord = time_coord(card)
    if coord is None:
        return "（上一章章卡无结构化时间坐标，无法做算术衔接校验）"
    elapsed, duration = coord
    end = elapsed + duration / 24.0
    return (f"elapsed_days={elapsed:g}（本章开始时故事已推进 {elapsed:g} 天），"
            f"duration_hours={duration:g}（本章持续 {duration:g} 小时），"
            f"本章结束坐标={end:g} 天")


def validate_timeline(prev_card: dict | None, card: dict) -> list[dict]:
    """算术校验章卡时间坐标，返回 hard error 列表（空 = 通过）。

    prev_card 为 None（第一章）时只校验本章字段合法性与非负时长。
    """
    errors: list[dict] = []

    for key in TIME_COORD_KEYS:
        if key not in card or card.get(key) is None or str(card.get(key)).strip() == "":
            errors.append({
                "check": "time_contradiction",
                "description": f"Chapter Card 缺少结构化时间坐标字段 {key}",
                "evidence": f"{key} 为空",
                "fix_hint": f"补写 {key}（数字）：elapsed_days=故事开始至本章开始的天数，"
                            f"duration_hours=本章持续小时数",
            })
    if errors:
        return errors  # 字段不全时无法做后续算术

    elapsed = _to_number(card.get("elapsed_days"))
    duration = _to_number(card.get("duration_hours"))
    if elapsed is None or duration is None:
        bad = [k for k in TIME_COORD_KEYS if _to_number(card.get(k)) is None]
        errors.append({
            "check": "time_contradiction",
            "description": f"时间坐标字段非数值: {bad}",
            "evidence": ", ".join(f"{k}={card.get(k)!r}" for k in bad),
            "fix_hint": "elapsed_days 与 duration_hours 必须是数字（天数/小时数）",
        })
        return errors

    if duration <= 0:
        errors.append({
            "check": "time_contradiction",
            "description": f"chapter_time_span 为 {duration:g} 小时，时长必须为正数",
            "evidence": f"duration_hours={duration:g}",
            "fix_hint": "修正 duration_hours；若剧情确实瞬时完成，写最小合理时长（如 0.5）",
        })
        return errors

    if elapsed < -EPS:
        errors.append({
            "check": "time_contradiction",
            "description": f"elapsed_days={elapsed:g} 为负，故事开始前不能有正文",
            "evidence": f"elapsed_days={elapsed:g}",
            "fix_hint": "第一章 elapsed_days 应为 0；后续章节坐标只增不减",
        })

    prev_coord = time_coord(prev_card) if isinstance(prev_card, dict) else None
    if prev_coord is not None:
        prev_elapsed, prev_duration = prev_coord
        prev_end = prev_elapsed + prev_duration / 24.0
        if elapsed + EPS < prev_end:
            errors.append({
                "check": "time_contradiction",
                "description": (
                    f"时间倒流：上一章结束坐标为第 {prev_end:g} 天"
                    f"（elapsed_days={prev_elapsed:g} + duration_hours={prev_duration:g}），"
                    f"本章开始坐标为第 {elapsed:g} 天，早于上一章结束"
                ),
                "evidence": (
                    f"prev: elapsed_days={prev_elapsed:g}, duration_hours={prev_duration:g}; "
                    f"cur: elapsed_days={elapsed:g}, duration_hours={duration:g}"
                ),
                "fix_hint": (
                    f"把本章 elapsed_days 改为不小于 {prev_end:g}"
                    f"（若紧接上一章则为 {prev_end:g}），并同步修改 time_anchor 文字"
                ),
            })

    return errors


def load_prev_card(db, book_id: int, chapter_no: int) -> dict | None:
    """读取上一章章卡 JSON；第一章或上一章无卡返回 None。"""
    if chapter_no <= 1:
        return None
    row = db.execute(
        "SELECT chapter_card FROM chapters WHERE book_id = ? AND chapter_no = ?",
        (book_id, chapter_no - 1),
    ).fetchone()
    if row is None or not row["chapter_card"]:
        return None
    try:
        return json.loads(row["chapter_card"])
    except (TypeError, ValueError):
        return None
