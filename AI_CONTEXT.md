# AI 开发快速入口（新会话读完 CLAUDE.md + PROJECT_STATUS.md + 本文件即可动手）

## 这个项目是什么

AI 小说生产流水线（Python + SQLite + DeepSeek）：选题（生成→检索查重→人工选定）→ Story Bible → Chapter Card → **Card Gate 质检（含零 token 时间线预检 + 重复模式升级）** → 写作 → 审稿/定点重写（含定向压缩/文风 pass）→ 一致性 → 记忆/新鲜度 → 导出。CLI 工具，无 Web。当前版本 V2.8（五项治理/供给闭环：重复治理、检索接入、选题查重、正文时间提取、篇幅/文风定向 pass）。

## 任务 → 文件路由（改什么去哪）

| 任务类型 | 位置 | 备注 |
|---|---|---|
| 改某 Agent 的判断/输出规则 | `prompts/<agent>.yaml` 优先，`agents/<agent>_agent.py` 兜底 | Prompt 是业务规则的主要载体 |
| 改流程编排（加步骤/改顺序/重试） | `core/pipeline.py`（PipelineRunner） | Agent 互不调用，一切流程在这里 |
| 改 LLM 调用/重试/成本统计 | `core/llm.py` | 所有模型调用唯一入口 |
| 改章卡质检规则 | `prompts/card_gate.yaml` + `agents/card_gate.py`（结构化检查部分） | 注意：发动机/Hook 重复只警告不 FAIL |
| 改章间时间线校验 | `core/timeline.py`（纯算术，零 token） | 时间坐标存 chapter_card JSON（elapsed_days/duration_hours），不碰 story_bible |
| 改正文内时间表述提取/比对 | `core/text_time.py`（中文时长/跳天正则 + 与章卡坐标比对） | EditorAgent.run 调 check_text_time：留痕+注入 problems，不单独触发重写；旧章卡兼容 skip |
| 改检索后端/缓存/重试 | `core/retrieval.py` + `config.yaml::retrieval` | 工具层非 Agent；enabled=true 时 PipelineRunner 构建并注入 market；测试用 httpx.MockTransport/FakeRetriever 零真实网络 |
| 改选题书名查重 | `core/title_check.py`（零 LLM）+ `main.py::cmd_verify_ideas` | verify-ideas 命令只供证据不拦截；结果存 books.idea JSON 的 title_check |
| 改重复治理闭环 | `core/repetition.py`（persistent_patterns/directives_text/escalation_text/pattern_in_card） | 连续 ≥2 章 overused_patterns→Outline 硬指令；章卡确定性复现→Gate hard error repetition_escalation |
| 改定向压缩/文风 pass | `core/pipeline.py`（_compress_plan/_style_plan/_run_targeted_pass）+ `config.yaml::writing.hard_over_ratio` / `config.yaml::style` | 确定性触发、一次机会、变差回退、不占 MAX_REWRITES 预算；采纳版本写回库内作后续基线 |
| 改数据库 | `database/schema.sql` | 需明确阶段需求才动，动完同步 ARCHITECTURE.md |
| 改 CLI | `main.py` | demo=单章流程；run=连续生产 |
| 改重写触发阈值 | `core/pipeline.py::REWRITE_SCORE_THRESHOLDS` + `need_rewrite()` | |
| 改测试替身/共享夹具 | `tests/fakes.py` / `tests/fixtures.py` | 禁止在测试文件里再定义 FakeLLM |
| 新增 Agent | `agents/<name>_agent.py` + `prompts/<name>.yaml` + 注册进 `agents/__init__.py` | 继承 BaseAgent |

## 核心文件（改前必读）

`core/pipeline.py`（编排）、`agents/base.py`（prompt 渲染 + memory_context）、`core/llm.py`（LLM 入口）、`core/story_bible.py`（Bible 存取）。其余按路由表读。

## 不要随便修改的文件

- `prompts/*.yaml` 的既有规则条款——每一条都是历次真机压测沉淀的教训（改前先看 CHANGELOG 对应条目）
- `core/pipeline.py` 的 Card Gate 重试语义与 need_rewrite 阈值
- 数据库 schema（books/chapters/reviews 被多处依赖）
- `.env` / `data/` / `novels/`（密钥与运行时数据，已在 .gitignore）

## 工作流约定

1. 测试：`venv/Scripts/python.exe -m unittest discover -s tests`，基线 257 项全绿，交付前必须全绿；测试零真实 API 消耗、零真实网络（retrieval 测试用 httpx.MockTransport / FakeRetriever）
2. 真机验证（demo/run）消耗真实 token，只在用户明确要求时执行；压测数据记入 PROJECT_STATUS.md
3. 完成阶段后：更新 PROJECT_STATUS.md + CHANGELOG.md（日期/内容/文件/风险/测试结果）
4. 每次修改前先想：会不会误伤"反创作警察"原则、会不会降低既有检查标准

## 常见陷阱

- Chapter Card 重试是**原地 UPDATE 同一行**（chapters 有 UNIQUE(book_id,chapter_no)），不要 INSERT 新行
- reviews 表是审计总线：editor/consistency/memory/novelty/card_gate 各写各的 agent 标记；Publisher 只导出 editor+consistency
- FakeLLM 按 prompt 关键词匹配：新增 Agent 的 prompt 不要与既有关键词（"生成 Chapter Card"、"Card Gate" 等）产生子串冲突
- **V2.4 B0 起 Consistency 有候选时会有第二次 LLM 调用**：初检关键词"一致性审查员"、确认关键词"硬冲突二次确认"（两者不得出现在对方模板中）；ScriptedLLM 序列需在 CONSISTENCY_FAIL 后插入确认响应；confirmation 模板见 prompts/consistency.yaml，确认层 temperature 0.2（config.yaml consistency.confirmation）
- 章卡字段全表在 `agents/outline_agent.py::CHAPTER_CARD_KEYS`，加字段要同步 outline.yaml、fixtures、card_gate 检查
- 时间判定是网文标准：分钟级出入是 warning，只有真矛盾才硬失败
- 章卡时间坐标 elapsed_days / duration_hours（V2.7 新增）由 Card Gate 结构化预检硬校验：缺失/非数值/非正时长/相对上一章倒流 = hard error；旧库无字段的章卡自动跳过（兼容）
- **V2.8 定向 pass 的 LLM 序列**（edit_chapter）：初稿评审后若触发压缩/文风 pass，会各多消耗 1 次 chat（rewrite）+ 1 次 chat_json（重评审）；测试 ScriptedLLM 序列要预留，短正文（<max_words×1.15）且评审无 cliche_hits/narration_density 字段时不触发
- **定向 pass 采纳后会把新版本写回 chapters.content**（作为后续重写基线）——rollback 场景不写回；最终版本在 edit_chapter 末尾统一落库，两处写库语义一致
- KeywordLLM 的 last_prompt 只记录最近一次 chat_json：断言多次调用的注入内容用 RecordingLLM 的 chat_prompts/json_prompts 列表
