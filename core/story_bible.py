"""Story Bible 存储与校验（小说设定的唯一事实来源）。

只有 StoryAgent 允许调用 save_story_bible 修改 Bible；
WriterAgent / EditorAgent / ConsistencyAgent 只能通过 load_story_bible 读取。
"""
import json

REQUIRED_SECTIONS = [
    "premise", "world", "characters", "factions", "locations",
    "timeline", "power_system", "glossary", "unresolved_threads", "forbidden_facts",
]

LIST_SECTIONS = [
    "characters", "factions", "locations", "timeline",
    "glossary", "unresolved_threads", "forbidden_facts",
]


def validate_story_bible(bible: dict) -> list[str]:
    """返回缺失的必需段落名列表，空列表表示通过。"""
    return [s for s in REQUIRED_SECTIONS if not bible.get(s)]


def normalize_bible(bible: dict) -> dict:
    """把 LLM 输出的零散结构规整为统一形态（就地修改并返回）。"""
    for key in LIST_SECTIONS:
        value = bible.get(key)
        if value is None:
            bible[key] = []
        elif isinstance(value, str):
            bible[key] = [value]
        elif not isinstance(value, list):
            bible[key] = [value]
    for key in ("premise", "world", "power_system"):
        value = bible.get(key)
        if value is None:
            bible[key] = ""
        elif isinstance(value, list):
            bible[key] = "\n".join(str(v) for v in value)
        elif not isinstance(value, str):
            bible[key] = json.dumps(value, ensure_ascii=False)
    return bible


def load_story_bible(db, book_id: int) -> dict:
    row = db.execute(
        "SELECT story_bible FROM books WHERE id = ?", (book_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"book {book_id} 不存在")
    if not row["story_bible"]:
        raise ValueError(f"book {book_id} 尚未建立 Story Bible")
    return json.loads(row["story_bible"])


def save_story_bible(db, book_id: int, bible: dict) -> dict:
    """归一化 + 校验后写入 books.story_bible。仅 StoryAgent 可调用。"""
    bible = normalize_bible(bible)
    missing = validate_story_bible(bible)
    if missing:
        raise ValueError(f"Story Bible 缺少段落: {missing}")
    db.execute(
        "UPDATE books SET story_bible = ?, updated_at = datetime('now','localtime') WHERE id = ?",
        (json.dumps(bible, ensure_ascii=False), book_id),
    )
    db.commit()
    return bible


def pick(item, *keys):
    """从 dict（或裸字符串）中提取第一个非空字段。"""
    if isinstance(item, dict):
        for k in keys:
            v = item.get(k)
            if v not in (None, ""):
                return v
        return ""
    return str(item)
