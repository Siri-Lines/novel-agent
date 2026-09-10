# 变更记录

格式：日期 / 版本 / 修改内容 / 涉及文件 / 风险 / 测试结果。

## 2026-09-10 · V2.3 第一阶段（Card Gate）

- **内容**：新增 Card Gate 章卡质检（Outline 之后、Writer 之前）：能力/机制授权、information_hidden 泄露、时间锚点、章卡自相矛盾为硬错误；发动机重复、Hook 同构只做 warning/feedback。质检失败带反馈重试章卡最多 2 次，两次失败标记 CARD_GATE_FAILED 且不调用 Writer。新增 DeepSeek 网络重试（指数退避 ≤2 次）与 JSON 截断重试（4 倍 max_tokens 一次）。压测驱动修复：writer.yaml 禁止结论句泄露 information_hidden；consistency.yaml 明确分钟级时间差归 warning。
- **文件**：新增 agents/card_gate.py、prompts/card_gate.yaml、tests/test_card_gate.py；修改 core/pipeline.py、core/llm.py、agents/outline_agent.py、agents/__init__.py、prompts/outline.yaml、prompts/writer.yaml、prompts/consistency.yaml、config.yaml、main.py、tests/fixtures.py、tests/test_llm.py、tests/test_pipeline.py、tests/test_memory.py
- **风险**：低。质检只拦未授权设定，不限制创作；旧测试仅因新增质检留痕断言而适配。
- **测试**：98/98 全绿（新增 31 项）。五章真机压测（Book #8）通过：Ch5 章卡被拦 3 个硬错误后修复通过，最终正文 0 硬冲突，64 次调用 1 次重试。

## 2026-09-10 · V2.2.1 能力边界与重复增量

- **内容**：Outline 增加能力/机制边界铁律（规则 12/13）；确立"重复是否有增量"判定取代机械去重；时间锚点三字段入章卡。
- **文件**：prompts/outline.yaml、agents/outline_agent.py、tests/test_pipeline.py
- **风险**：低（Prompt 规则层）。
- **测试**：67 项全绿；真机重跑第 2–5 章验证能力越界修复。

## 2026-09-10 · V2.2 连续生产与结构化记忆

- **内容**：Structured Chapter Memory（reviews 表 agent='memory'）、Novelty 检查（agent='novelty'）、produce_next_chapter 多章连续生产、memory_context 跨章注入、反模板化原则（情绪典当是剧情机制而非技能商店）。
- **文件**：agents/editor_agent.py、agents/base.py、core/pipeline.py、prompts/editor.yaml、main.py
- **风险**：低。
- **测试**：新增 test_memory.py，全量通过。

## 2026-09-10 · V2.1 审稿重写闭环

- **内容**：Editor 八项结构化评分、need_rewrite 阈值、定点重写（≤2 次）与版本对比取舍、Publisher 过滤非评审记录。
- **文件**：core/pipeline.py、agents/writer_agent.py、agents/editor_agent.py、agents/publisher_agent.py、prompts/writer.yaml、prompts/editor.yaml、tests/test_rewrite.py
- **风险**：低。
- **测试**：新增重写闭环测试，全量通过。

## 2026-09-10 · V1 基础系统

- **内容**：选题→Story Bible→章卡→写作→审稿→一致性→Markdown 导出全流程；Pipeline 状态机；SQLite 存储；统一 LLMClient。
- **文件**：全部初始文件。
- **风险**：—。
- **测试**：67 项基线。

## 2026-09-10 · 工程化整理（文档与轻量清理）

- **内容**：新增 CLAUDE.md / PROJECT_STATUS.md / ARCHITECTURE.md / AI_CONTEXT.md / CHANGELOG.md；测试 LLM 替身收敛至 tests/fakes.py（消除 5 份重复实现与跨测试文件导入）；删除 memory/ 空占位包；README 重写为当前真实状态；config.yaml 版本号更新为 2.3.0。
- **文件**：上述文档；tests/fakes.py（新增）；tests/*.py 导入调整；memory/（删除）；README.md、config.yaml
- **风险**：低（纯文档 + 测试替身归并，业务代码零改动）。
- **测试**：98/98 全绿。
