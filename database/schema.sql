-- AI Novel Agent V1 数据库结构
-- 数据模型：Book / Chapter / Character / Location / Event / Fact / PlotThread / Review

-- 书：每行一部小说，status 由 Pipeline 状态机管理
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT '未命名',
    genre TEXT,
    idea TEXT,
    market_analysis TEXT,
    story_bible TEXT,
    status TEXT NOT NULL DEFAULT 'IDEA',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 章节：chapter_card 存本章目标/冲突/看点；content 存 Markdown 正文
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    volume_no INTEGER,
    chapter_no INTEGER NOT NULL,
    title TEXT,
    chapter_card TEXT,
    content TEXT,
    status TEXT NOT NULL DEFAULT 'DRAFT',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (book_id, chapter_no)
);

-- 人物
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT,
    description TEXT,
    first_appear_chapter INTEGER,
    status TEXT NOT NULL DEFAULT 'ACTIVE'
);

-- 地点
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT
);

-- 事件（时间线）
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    chapter_id INTEGER REFERENCES chapters(id) ON DELETE SET NULL,
    timeline_order INTEGER
);

-- 设定事实（一致性检查依据）
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    category TEXT,
    statement TEXT NOT NULL,
    source TEXT
);

-- 伏笔 / 情节线
CREATE TABLE IF NOT EXISTS plot_threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN',
    plant_chapter INTEGER,
    pay_off_chapter INTEGER
);

-- 审稿记录（EditorAgent / ConsistencyAgent 输出）
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    chapter_id INTEGER REFERENCES chapters(id) ON DELETE SET NULL,
    agent TEXT NOT NULL,
    score REAL,
    issues TEXT,
    summary TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
