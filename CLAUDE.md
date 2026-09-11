# Novel Agent — 项目规范（长期稳定，勿写临时信息）

AI 小说生产系统：选题 → Story Bible → Chapter Card → Card Gate 质检 → 写作 → 审稿重写 → 一致性检查 → 记忆/新鲜度 → Markdown 导出。CLI 入口 `main.py`，无 Web 前端。

## 技术栈

Python 3.11+（本机 3.14，venv 在 `venv/`）· SQLite（stdlib sqlite3）· YAML Prompt 模板（string.Template）· OpenAI 兼容 API（DeepSeek deepseek-chat）· unittest（无 pytest）

## 核心架构原则（不可违背）

1. **Pipeline 是唯一编排者**：所有 Agent 由 `core/pipeline.py` 的 PipelineRunner 调度；Agent 之间禁止互相调用；新 Agent 必须注册进 `agents/__init__.py` 的 AGENT_REGISTRY。
2. **Story Bible 是唯一事实来源**（`books.story_bible`）：只有 StoryAgent 能写；其余 Agent 只读。
3. **一切 AI 输出落 reviews 表留痕**：editor / consistency / memory / novelty / card_gate 各有 `agent` 标记；Publisher 只导出 editor+consistency。
4. **Prompt 与代码分离**：所有提示词在 `prompts/<agent_name>.yaml`，模板变量用 `$var`；改行为先改 Prompt，再改代码兜底。
5. **所有 LLM 调用必须走 `core/llm.py` 的 LLMClient**（chat / chat_json），禁止自行创建客户端。

## 开发规范

- **测试**：`venv/Scripts/python.exe -m unittest discover -s tests`（Git Bash）必须全绿才能交付。测试只能用 FakeLLM 替身（`tests/fakes.py`），禁止消耗真实 API。
- **流程规则**：Chapter Card 质检失败由 Outline 重试（最多 2 次），Writer 绝不用于"拯救坏章卡"；发动机重复/Hook 同构只做 warning/feedback，不做硬失败——Card Gate 不是创作警察。
- **不降低检查标准**：禁止为了让测试通过或指标好看而削弱既有规则（V2.2.1 起的原则）。
- **版本与文档**：功能里程碑按 V2.x 阶段推进；完成一个阶段后更新 PROJECT_STATUS.md 与 CHANGELOG.md。
- **分阶段交付**：按用户划定的阶段推进，每阶段完成后停下等确认，不要过度工程化。

## 禁止事项

- 不提交 `.env`、`data/`、`novels/`（已在 .gitignore）
- 不修改数据库 schema 除非有明确的阶段需求
- 不大规模重构核心逻辑；不为了"代码漂亮"改代码
- 不删除不确定是否有用的代码；删除前必须说明理由
- 真机生产（demo / run）消耗真实 DeepSeek API 与 token，测试/调试一律用 FakeLLM

## 委托路由（WorkBuddy）

MCP 工具 `delegate_agent`（服务器 `workbuddy`）把低成本任务委托给 CodeBuddy CLI（WB）执行，节省主模型 token。CC 只做：理解需求、分流、决策、Review。

**任务分级与模型路由**（能让 WB 做就不让 CC 做；每次调用必须显式传 `model`）：
- **Level 0 → `glm-5.3-flash`**：文件搜索、grep/定位、读码、日志分析、测试执行、简单测试修改、文档/格式整理、简单机械修改、已明确方案的小修改。
- **Level 1 → `deepseek-v4-pro`**：普通 bug 修复、普通功能实现、边界明确的多文件修改、测试编写、普通重构、按 CC 已定方案实现。WB 执行 + CC Review：CC 只查关键 diff 与测试结果，不重做。
- **Level 2 → `deepseek-v4-pro`**（复杂 Debug 或普通模型连续失败后可考虑 `kimi-k3-1`，由 CC 判断，不默认用昂贵模型）：跨核心模块修改、复杂 Debug、多轮分析、上下文理解困难、WB 连续失败、需方案权衡——CC 决策，WB 执行。
- **Level 3 CC 主导**：架构设计、核心技术决策、MCP/编排核心机制、数据模型、核心接口、安全问题、最终 Review；WB 只作调查/实现/验证执行层，如需委托按 Level 1/2 选模型。
- **`auto` 不作默认**：仅当 CC 无法判断任务复杂度、想交给 CodeBuddy 自动路由、或做路由实验时使用。禁止无 `model` 调用落入 CLI 默认 `hy4-preview-f`。

**delegate_agent 调用规范**：
- 必须显式传 `model`（按上表选择；省略会落入 CLI 默认 `hy4-preview-f`，属违规）。例外：明确选择 `auto`。
- 必须显式传 `cwd`（项目绝对路径；CodeBuddy 权限按 cwd 作用域，不传会拒绝读项目外文件）。
- `permission_mode` 默认 `default`（只读 Read/Glob/Grep/分析）；写文件升 `acceptEdits`；执行命令/跑测试必须 `bypassPermissions`（实测：headless 下 `acceptEdits` 仍拒绝 Bash），此时 task 中须写明"禁止修改任何文件"。
- `task` 必须自包含（绝对路径 + 全部上下文，WB 无法追问），末尾必须附加统一输出协议：

```text
【委托完成后必须使用以下格式返回，禁止输出无关长篇解释】

STATUS: success / partial / failed

SUMMARY:
一句话说明完成了什么。

FILES_CHANGED:
- file/path（没有修改：none）

TESTS:
- test/command: passed / failed（没有运行：not run + 原因）

RISKS:
- none 或列出剩余风险

BLOCKERS:
- none 或列出阻塞原因

NEXT_ACTION:
- none 或说明建议的下一步
```

**失败升级与熔断**：
- 同一任务 WB 最多自动尝试 2 次；第 2 次必须针对第 1 次失败原因修复，禁止无限重试。
- 执行类失败（命令写错、测试失败、路径错、小范围代码错、环境问题）→ 允许 WB 第 2 次修复。
- 上下文理解类失败（不理解项目架构/核心流程/任务意图、修改方向错误）→ 不做第 3 次尝试，直接升级 CC。

**避免重复劳动**：WB 已完成的阅读/定位/修改/测试，CC 只消费其结构化结果（STATUS/SUMMARY/FILES_CHANGED/TESTS/RISKS/BLOCKERS/NEXT_ACTION）并抽查必要 diff，不重新扫描整个项目。

## 新会话快速入口

按序读取：CLAUDE.md（本文件，自动加载）→ PROJECT_STATUS.md（当前状态）→ AI_CONTEXT.md（任务→文件路由）。需要理解架构细节时再读 ARCHITECTURE.md。
