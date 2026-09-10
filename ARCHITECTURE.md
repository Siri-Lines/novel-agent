# 系统架构（理解系统的地图；改代码前先看 AI_CONTEXT.md 的快速路由）

## 整体结构

```
用户 CLI (main.py)
   └─ PipelineRunner (core/pipeline.py)  ← 唯一编排者，Agent 互不调用
        ├─ 状态机 Pipeline: IDEA→SELECTED→WORLD_BUILT→OUTLINED→WRITING→EDITING
        │                    →CONSISTENCY_CHECK→HUMAN_REVIEW→APPROVED→EXPORTED
        └─ 9 个 Agent (agents/, 由 AGENT_REGISTRY 统一实例化):
             market → idea → story → outline → card_gate → writer
             → editor → consistency → publisher
```

无前端。用户通过 `main.py demo`（单章）与 `main.py run`（连续生产）交互；所有中间产物落 SQLite。

## 数据流（单章生产链）

```
选题/市场分析 → Story Bible(唯一事实来源) → Chapter Card
  → CARD_GATE(质检, 失败→Outline带反馈重试≤2次, 再失败=CARD_GATE_FAILED且不调用Writer)
  → Writer 正文 → Editor 评审 → need_rewrite? → Writer 定点重写(≤2次, 变差即停)
  → Consistency 检查(hard_conflicts>0 → 回退EDITING) → Chapter Memory → Novelty 检查
  → 下一章(produce_next_chapter) / 导出
```

## AI 调用链

`Agent.run() → BaseAgent.messages() 渲染 prompts/<name>.yaml → LLMClient.chat/chat_json → JSON/正文`
LLMClient（core/llm.py）：网络错误指数退避重试 ≤2 次（连接/超时/429/5xx，逻辑错误不重试）；JSON 截断时以 4 倍 max_tokens 重试一次；`call_count`/`retry_count` 供成本统计。

## Memory / 上下文机制（全部落 SQLite，无独立记忆服务）

| 层 | 存储 | 用途 |
|---|---|---|
| Story Bible | `books.story_bible` + 派生表 characters/locations/events/facts/plot_threads | 世界观唯一事实来源 |
| Chapter Memory | reviews 表 `agent='memory'` | 人物状态/能力代价/伏笔/禁重复，跨章注入各 Agent Prompt（BaseAgent.memory_context） |
| Novelty | reviews 表 `agent='novelty'` | 重复风险/发动机/结构相似度/过度模式 |
| Card Gate 留痕 | reviews 表 `agent='card_gate'` | 每次质检结果（含失败原因） |

## Prompt 体系

`prompts/<agent>.yaml`：system/user 两段模板，`$var` 占位（string.Template.safe_substitute，缺失变量不报错）。特例：editor.yaml 含 6 段（评审 + memory + novelty 各 system/user）；writer.yaml 含 rewrite_system/rewrite_user（定点重写模式）。改行为优先改 Prompt，代码只做结构兜底（如 setdefault 补字段）。

## 数据库（database/schema.sql，8 表）

books（含状态机 status）/ chapters（chapter_card+content，UNIQUE(book_id,chapter_no)）/ characters / locations / events / facts / plot_threads / **reviews（通用审计表：agent+score+issues JSON+summary）**

## 核心文件职责

| 文件 | 职责 |
|---|---|
| main.py | CLI：init/agents/pipeline/status/demo/run |
| core/pipeline.py | 状态机 + 流程编排 + need_rewrite 阈值 + Card Gate 重试闭环 |
| core/llm.py | 统一 LLM 调用 + 重试 + 计数 |
| core/story_bible.py | Bible 校验/归一化/存取 |
| core/config.py | .env + config.yaml 加载，相对路径解析 |
| database/db.py, schema.sql | 连接与建表 |
| agents/base.py | Agent 基类：prompt 渲染 + memory_context 聚合 + 工具方法 |
| agents/outline_agent.py | Chapter Card 生成（支持 gate 重试原地 UPDATE） |
| agents/card_gate.py | 章卡质检：结构化检查（零 token）+ 轻量 LLM 判断 |
| agents/editor_agent.py | 评审 + remember（记忆）+ check_novelty（新鲜度） |
| agents/writer_agent.py | 正文 + 定点重写 |
| prompts/*.yaml | 各 Agent 提示词（含 V2.x 全部业务规则） |
| tests/fakes.py | 测试 LLM 替身（KeywordLLM/StaticLLM/ScriptedLLM/RecordingLLM） |
| tests/fixtures.py | 共享夹具（BIBLE/CARD/GATE_PASS/GATE_FAIL） |

## 依赖规则

- `core/` 不依赖 `agents/`；`agents/` 依赖 `core/`（story_bible、base）
- Agent 之间禁止直接 import 调用（只共享 core 工具函数）
- `tests/` 只依赖被测模块 + fakes/fixtures（禁止跨测试文件 import）
- Publisher 只读不写；StoryAgent 是 Bible 唯一写者

## 测试体系

unittest discover（`tests/` 下 8 个测试模块 + fakes.py/fixtures.py 两个支撑文件，98 项全绿基线）。全部用替身 LLM，零 API 消耗。test_card_gate.py 覆盖 V2.3 质检/重试全部场景；test_llm.py 覆盖网络重试与截断重试。
