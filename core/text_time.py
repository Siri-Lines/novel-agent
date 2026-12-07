"""正文时间表述提取与章卡坐标比对（V2.8 P1b，零 token 纯代码）。

解决的问题（W3 真机暴露的两个漏网）：
- Ch9 型"超卡 span"：正文时长表述明显超过章卡 duration_hours
  （子区间时长不可能超过全章时长——确定性判定）
- Ch7 型跨天漂移：正文出现"第二天/三天后"式跳天标记，但章卡时长不足一天

设计边界：
- 只提取显式时长/跳天表述，不解读语义（"明天再说"式对白引用会带来噪声，
  因此所有产出只做 warning 级留痕，不硬失败）
- 同章内部自相矛盾（"二十分钟"vs"明天午夜"指同一等待）纯代码无法判定
  指代，仍由 Editor prompt 的时间表述检查要点负责（V2.7）
- 旧格式章卡（无 duration_hours）自动跳过（兼容）
- 产出接入 EditorAgent.run：写入 review["time_expression_check"] 留痕；
  findings 追加进 problems（Writer 定点重写可见），但不单独触发 need_rewrite
"""
from __future__ import annotations

import re

# ---- 中文数字解析（覆盖网文常见量级，百位以内足够） ----
_CN_DIGITS = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}

# 显式时长：数字（中文或阿拉伯，或"半"）+ 单位
_DURATION_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?|半|[零一两二三四五六七八九十百千]+(?:[零一两二三四五六七八九]?[十百千]?[零一两二三四五六七八九]?))"
    r"(个?半?)(小时|钟头|分钟|天|日|夜|周|星期|礼拜|月)"
)

# 跳天标记：新的一天开始（区别于"三天"这种时长表述）
_DAY_JUMP_RE = re.compile(
    r"(第[一二三四五六七八九十百0-9]+天|次[日天]|翌日|隔[日天]|"
    r"[一两二三四五六七八九十百0-9]+天[之以]?[后後])"
)

_UNIT_HOURS = {
    "分钟": 1 / 60, "小时": 1.0, "钟头": 1.0,
    "天": 24.0, "日": 24.0, "夜": 24.0,
    "周": 168.0, "星期": 168.0, "礼拜": 168.0, "月": 720.0,
}

# 半单位：如"一个半小时""半个钟头"——保守取整单位，避免过度解析
_HALF_SUFFIX = "半"

EPS = 1e-6


def parse_cn_number(text: str) -> float | None:
    """中文/阿拉伯数字转 float；无法解析返回 None。"""
    text = text.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    # 纯中文数字（含 十/百 组合，如 二十三、一百零五）
    if all(ch in _CN_DIGITS or ch in _CN_UNITS for ch in text):
        total, current = 0, 0
        for ch in text:
            if ch in _CN_DIGITS:
                current = _CN_DIGITS[ch]
            else:
                unit = _CN_UNITS[ch]
                if current == 0:
                    current = 1
                if unit == 10:
                    total += current * 10
                else:
                    total += current * unit
                current = 0
        return float(total + current)
    return None


def extract_time_expressions(text: str) -> dict:
    """提取正文中的显式时长与跳天标记（纯代码，不解读语义）。

    跳天标记先提取并把覆盖区间掩掉——否则"第二天"里的"二天"、
    "三天后"里的"三天"会被时长正则误认成 48/72 小时的时长表述。
    """
    text = text or ""
    day_jumps = []
    masked = list(text)
    for m in _DAY_JUMP_RE.finditer(text):
        day_jumps.append(m.group(0))
        for i in range(*m.span()):
            masked[i] = "□"
    masked_text = "".join(masked)

    durations = []
    for m in _DURATION_RE.finditer(masked_text):
        num_part, half_part, unit = m.group(1), m.group(2) or "", m.group(3)
        if num_part == "半":
            value = 0.5
        else:
            value = parse_cn_number(num_part)
        if value is None:
            continue
        hours = value * _UNIT_HOURS[unit]
        if _HALF_SUFFIX in half_part and num_part != "半":
            hours += _UNIT_HOURS[unit] / 2  # "一个半小时"
        durations.append({"text": m.group(0), "hours": round(hours, 4)})

    return {
        "durations": durations,
        "max_duration_hours": max((d["hours"] for d in durations), default=0.0),
        "day_jump_count": len(day_jumps),
        "day_jump_samples": day_jumps[:5],
    }


def check_text_time(content: str, card: dict) -> dict:
    """正文时间表述 vs 章卡时间坐标比对，返回留痕结构（零 token）。

    findings 为 warning 级（描述+证据+修法），不构成硬失败；
    章卡无 duration_hours（旧格式）时返回 skipped。
    """
    if not isinstance(card, dict) or card.get("duration_hours") in (None, ""):
        return {"skipped": True, "reason": "章卡无 duration_hours（旧格式），跳过比对"}

    try:
        span_hours = float(card["duration_hours"])
    except (TypeError, ValueError):
        return {"skipped": True, "reason": "duration_hours 非数值，跳过比对"}

    stats = extract_time_expressions(content)
    findings = []

    # 检查 1：正文出现的最长显式时长超过全章 span（子区间不可能超过整体）
    max_hours = stats["max_duration_hours"]
    if max_hours > span_hours + EPS:
        longest = max(stats["durations"], key=lambda d: d["hours"])
        findings.append({
            "check": "duration_exceeds_card",
            "description": (f"正文出现时长表述「{longest['text']}」（约 {longest['hours']:g} 小时），"
                            f"超过章卡 duration_hours={span_hours:g}——子区间时长不应超过全章时长"),
            "evidence": longest["text"],
            "fix_hint": (f"要么把章卡 duration_hours 修正为不小于 {longest['hours']:g}，"
                         f"要么修改正文时长表述"),
        })

    # 检查 2：正文有跳天标记但章卡时长不足（每个跳天标记至少隐含 24 小时）
    implied_min = 24.0 * stats["day_jump_count"]
    if implied_min > span_hours + EPS:
        samples = "、".join(stats["day_jump_samples"][:3])
        findings.append({
            "check": "day_jump_exceeds_card",
            "description": (f"正文出现 {stats['day_jump_count']} 处跳天表述（{samples}），"
                            f"隐含至少 {implied_min:g} 小时，超过章卡 duration_hours={span_hours:g}"),
            "evidence": samples,
            "fix_hint": "对齐章卡 duration_hours 与正文的跳天表述（Ch9 型超卡 span 漂移）",
        })

    return {
        "skipped": False,
        "duration_hours": span_hours,
        "duration_count": len(stats["durations"]),
        "max_duration_hours": max_hours,
        "day_jump_count": stats["day_jump_count"],
        "findings": findings,
        "passed": not findings,
    }
