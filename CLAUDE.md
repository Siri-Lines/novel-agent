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

## 新会话快速入口

按序读取：CLAUDE.md（本文件，自动加载）→ PROJECT_STATUS.md（当前状态）→ AI_CONTEXT.md（任务→文件路由）。需要理解架构细节时再读 ARCHITECTURE.md。
