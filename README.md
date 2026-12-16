> **项目状态｜已停止开发（2026-12-16）**  
> 本项目已停止主动开发。虽然已经搭建了多 Agent 写作流水线、Story Bible、章节记忆、质检与一致性检查等机制，但在实际长篇创作中，跨章节、跨阶段的长期故事一致性问题仍未得到可靠解决；生成内容也存在明显的题材与叙事套路重复，同质化严重，缺乏足够的原创性与真正属于作品自身的创造力。现有机制未能把这些核心问题解决到可接受的程度，因此不再继续堆叠检查规则或功能。仓库保留现有代码、实验与问题记录，作为一次 AI 长篇创作系统的探索记录；不代表系统已具备稳定的长篇小说生产能力。

# AI Novel Agent

从「小说选题」到「章节生成 + Card Gate 质检 + AI 审稿重写 + 一致性检查 + Markdown 导出」的 AI 小说生产系统。当前版本 **V2.3 第一阶段（Card Gate）**。

> 开发/维护文档（给 AI 会话与协作者）：`CLAUDE.md`（规范）→ `PROJECT_STATUS.md`（当前状态）→ `AI_CONTEXT.md`（任务路由）→ `ARCHITECTURE.md`（架构详情）→ `CHANGELOG.md`（历史）。

## 功能

- 市场/题材分析、批量选题
- Story Bible（世界观唯一事实来源）
- Chapter Card 大纲 + **Card Gate 章卡质检**（Writer 动笔前拦截未授权设定/信息泄露/时间矛盾）
- 章节正文生成 + 定点重写闭环（≤2 次，变差自动保留上一版）
- AI 审稿（8 项评分 / AI 味检测）与一致性检查（人物/时间线/设定/伏笔/能力边界）
- 结构化 Chapter Memory + Novelty 新鲜度检查（跨章连续性）
- 连续多章生产（`produce_next_chapter`）
- 本地 Markdown 导出

不做：平台自动投稿、Web UI、多用户、向量数据库。

## 技术栈

Python 3.11+（本机 3.14）· SQLite · YAML · OpenAI 兼容 LLM API（DeepSeek deepseek-chat）· unittest

## 目录结构

```
agents/          # 9 个 Agent（互不调用，由 Pipeline 调度）
core/            # pipeline（编排）/ llm（统一调用+重试）/ story_bible / config
prompts/         # 每个 Agent 的提示词模板（业务规则的主要载体）
database/        # SQLite 连接与 schema
tests/           # 98 项单元测试（fakes.py 提供 LLM 替身，零 API 消耗）
data/            # 运行时 SQLite（gitignored）
novels/          # Markdown 导出（gitignored）
main.py          # CLI 入口
config.yaml      # 全局配置（llm 重试 / card_gate / writing / pipeline）
```

## 安装

```bash
cd "D:/Project/Novel agent"
python -m venv venv && venv/Scripts/activate   # Git Bash: source venv/Scripts/activate
pip install -r requirements.txt
cp .env.example .env        # 填入 OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL
python main.py init         # 初始化数据库
```

## 运行

```bash
python main.py status       # 检查环境与配置
python main.py agents       # 列出所有 Agent
python main.py pipeline     # 查看 Pipeline 状态机
python main.py demo         # 单章生产链 Demo（消耗真实 API）
python main.py run --book <id> --to <n>   # 连续生产后续章节（消耗真实 API）
```

生产链：选题 → Story Bible → Chapter Card → **Card Gate**（失败自动带反馈重试，最多 2 次）→ 写作 → Editor 审稿重写闭环 → Consistency → Chapter Memory / Novelty → 导出到 `novels/<书名>/`。

## 测试

```bash
python -m unittest discover -s tests -v
```

所有 LLM 调用均为 mock（`tests/fakes.py`），不消耗 API；交付前必须全绿（基线 98 项）。

## Pipeline 状态机

```
IDEA → SELECTED → WORLD_BUILT → OUTLINED → WRITING → EDITING
     → CONSISTENCY_CHECK → HUMAN_REVIEW → APPROVED → EXPORTED
```

失败回退：`EDITING → WRITING`、`CONSISTENCY_CHECK → EDITING`、`HUMAN_REVIEW → CONSISTENCY_CHECK`。

## Agent 列表

| Agent | 职责 |
|---|---|
| MarketAgent | 市场/题材分析 |
| IdeaAgent | 批量生成选题 |
| StoryAgent | 建立 Story Bible（唯一写者） |
| OutlineAgent | Chapter Card（支持 Card Gate 重试） |
| CardGateAgent | 章卡质检（Writer 前拦截） |
| WriterAgent | 章节正文 + 定点重写 |
| EditorAgent | 审稿评分 + Chapter Memory + Novelty 检查 |
| ConsistencyAgent | 人物/时间线/设定/伏笔/能力边界一致性 |
| PublisherAgent | Markdown 导出（不调用 LLM） |

## 数据模型

books / chapters / characters / locations / events / facts / plot_threads / **reviews**（通用审计表：editor / consistency / memory / novelty / card_gate 各写各的 `agent` 标记），见 `database/schema.sql`。

## 核心设计原则

1. Agent 之间不直接调用，统一由 Pipeline 调度
2. Story Bible 是唯一事实来源；Writer/Editor/Consistency 只读
3. 所有 LLM 调用统一走 `core/llm.py`（含网络重试与截断重试）
4. 所有 Prompt 存放在 `prompts/`，与代码分离；改行为优先改 Prompt
5. 一切 AI 输出落 reviews 表留痕
6. Card Gate 不是创作警察：只拦未授权设定与明显结构机械复制，发动机/Hook 重复只反馈不 FAIL
7. 检查标准不可为通过率妥协
