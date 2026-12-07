"""选题书名查重（V2.8 P1a 选题两层分离：创意生成 → 检索验证 → 人工选定）。

零 LLM：纯代码对检索结果做书名占用/近名碰撞判定，结果写入 books.idea 的
title_check 字段，供人工选定时参考。本模块只供给证据，不做任何拦截——
选题决策权在人。

风险分级（与 2026-09-12 Book #9 撞名事故的经验对齐）：
- high    检索结果标题与候选书名存在规范化包含关系（任一方向）
          → 名称已被占用或高度碰撞（如《长生剑匣》vs《长生剑匣之剑道》）
- medium  存在 ≥2 字公共子串（排除"小说/阅读"等通用词）
          → 近名碰撞（如《灰烬男爵》vs《灰烬领主》共享"灰烬"）
- low     本次搜索未发现碰撞信号
- unknown 检索失败 / 无书名 / 检索未启用

注意：low 不等于"安全"，只代表"本次搜索范围未发现"——检索覆盖有限
（单一后端、前 N 条结果），最终改名/避重决策由人做。
"""
from __future__ import annotations

import re

# 书名比对时剔除的标点与空白（规范化）
_PUNCT_RE = re.compile(r"[\s，。！？、；：·—\-《》〈〉【】\[\]()（）\"'‘’“”|:：!?,.]+")

# 结果标题里的高频通用词：公共子串命中这些词不构成碰撞信号
GENERIC_WORDS = {
    "小说", "网文", "阅读", "免费", "全本", "最新", "章节", "笔趣", "下载",
    "知乎", "百科", "贴吧", "书评", "连载", "完本", "作者", "在线", "全文",
    "正文", "首发", "书库", "读客",
}

NEAR_MIN_LEN = 2  # 近名碰撞的最小公共子串长度


def normalize_title(text: str) -> str:
    """规范化书名：去空白/标点，统一小写（英文书名大小写不敏感）。"""
    return _PUNCT_RE.sub("", str(text or "")).lower()


def _longest_common_substring(a: str, b: str) -> str:
    """最长公共子串（书名都很短，O(len_a*len_b) DP 足够）。"""
    if not a or not b:
        return ""
    best, best_len = "", 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best_len:
                    best_len = cur[j]
                    best = a[i - best_len:i]
        prev = cur
    return best


def classify_match(candidate: str, result_title: str) -> tuple[str, str]:
    """判定候选书名与单条检索结果标题的碰撞类型。

    返回 (match_type, matched_fragment)：
    match_type ∈ "exact" / "near" / "none"
    """
    cand = normalize_title(candidate)
    res = normalize_title(result_title)
    if not cand or not res:
        return "none", ""
    if cand in res or res in cand:
        return "exact", candidate if res in cand else result_title
    common = _longest_common_substring(cand, res)
    if len(common) >= NEAR_MIN_LEN and common not in GENERIC_WORDS:
        return "near", common
    return "none", ""


def check_title(retrieval, title: str, query: str | None = None) -> dict:
    """对一个候选书名执行检索查重，返回 title_check 结构（零 LLM）。

    retrieval：core.retrieval.RetrievalClient（或任何带 search(query) 的替身）。
    检索异常不抛出——记为 risk=unknown + error，由人决定是否重查。
    """
    title = str(title or "").strip()
    if not title:
        return {"risk": "unknown", "error": "候选选题缺少书名", "results": []}
    query = query or f"{title} 小说"
    try:
        results = retrieval.search(query)
    except Exception as exc:  # 检索失败不阻断选题流程
        return {"risk": "unknown", "error": f"检索失败: {exc}", "query": query,
                "results": []}

    exact_hits, near_hits = [], []
    items = []
    for r in results[:10]:
        items.append({"title": r.title, "url": r.url})
        match_type, frag = classify_match(title, r.title)
        if match_type == "exact":
            exact_hits.append(r.title)
        elif match_type == "near":
            near_hits.append({"result_title": r.title, "common": frag})

    if exact_hits:
        risk, match_type = "high", "exact"
    elif near_hits:
        risk, match_type = "medium", "near"
    else:
        risk, match_type = "low", "none"

    return {
        "query": query,
        "risk": risk,
        "match_type": match_type,
        "exact_matches": exact_hits,
        "near_matches": near_hits,
        "results": items,
        "note": ("low 只代表本次搜索范围未发现碰撞，不等于安全；"
                 "改名/避重决策由人做" if risk == "low" else
                 "检索结果与候选书名存在碰撞信号，建议人工点开来源核实"),
    }
