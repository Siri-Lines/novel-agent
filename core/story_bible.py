"""Story Bible 存储与校验（小说设定的唯一事实来源）。

只有 StoryAgent 允许调用 save_story_bible 修改 Bible；
WriterAgent / EditorAgent / ConsistencyAgent 只能通过 load_story_bible 读取。

V2.11：新增三段事实锁定表（protagonist_facts / world_facts / relationship_facts）
为必需段落——只在 save 时校验，旧书（load 路径）不受影响。
"""
import json

REQUIRED_SECTIONS = [
    "premise", "world", "characters", "factions", "locations",
    "timeline", "power_system", "glossary", "unresolved_threads", "forbidden_facts",
    "protagonist_facts", "world_facts", "relationship_facts",
]

LIST_SECTIONS = [
    "characters", "factions", "locations", "timeline",
    "glossary", "unresolved_threads", "forbidden_facts", "relationship_facts",
]

# 事实锁定表（V2.11）：dict 段落，None 兜底为空 dict
DICT_SECTIONS = ("protagonist_facts", "world_facts")

# 事实锁定表内必须存在的键（缺失时校验失败，保证锁定表结构可消费）
DICT_SECTION_KEYS = {
    "protagonist_facts": (
        "age", "identity", "ability", "personality", "current_goal",
        "long_term_goal", "known", "unknown", "resources", "costs",
    ),
    "world_facts": (
        "confirmed_rules", "unconfirmed_rules", "known_factions",
        "known_limits", "ability_boundaries", "forbidden",
    ),
}


def validate_story_bible(bible: dict) -> list[str]:
    """返回缺失/不合规的必需段落名列表，空列表表示通过。"""
    missing = [s for s in REQUIRED_SECTIONS if not bible.get(s)]
    # 事实锁定表结构校验：段落存在但缺关键键 = 锁定表不完整（同样视为缺失）
    for section, keys in DICT_SECTION_KEYS.items():
        data = bible.get(section)
        if isinstance(data, dict):
            missing += [f"{section}.{k}" for k in keys if k not in data]
    return missing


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
    for key in DICT_SECTIONS:  # 事实锁定表（V2.11）
        if bible.get(key) is None:
            bible[key] = {}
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
