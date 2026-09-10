# 变更记录

格式：日期 / 版本 / 修改内容 / 涉及文件 / 风险 / 测试结果。

## 2026-09-10 · V2.4 Phase A（Card Compliance 观测性检查）

- **内容**：EditorAgent 新增 check_card_compliance()：复用 Card Gate 的 NEW_EXTENSION_PATTERNS/NO_NEW_POWER_MARKERS 做零 token 确定性越权扫描（卡声称无新增能力时扫描正文扩展措辞，每模式上限 3 条），轻量 LLM 做三档判定——information_hidden 逐条 unmentioned/implied/leaked（"可以让读者怀疑，不能让正文替读者确认"）、能力/机制越权、main_event/payoff/foreshadowing 节拍兑现（文学化执行豁免）。代码确定性组装 card_compliance{passed, violations, hidden_info_leaks, unauthorized_expansions, missing_required_beats} + hidden_info_assessment，写入 reviews agent='card_compliance'（不改 schema）。edit_chapter 在首次评审前调用（Writer→Editor 之间），**只留痕：不阻断、不触发重写、不改 need_rewrite、不改状态机、不改 Editor 评分**。Writer 输入新增"本章隐藏信息执行边界"（由 information_hidden 代码渲染逐条"允许怀疑/禁止确认"约束，run 与 rewrite 均注入，零新增 LLM 调用，非关键词黑名单）。
- **文件**：prompts/editor.yaml（compliance 模板）、prompts/writer.yaml、agents/editor_agent.py、agents/writer_agent.py、core/pipeline.py（edit_chapter 一处 + 返回值）、main.py（run 报告字段）、tests/fixtures.py（COMPLIANCE_OK/FAIL）、tests/test_card_compliance.py（新增）；tests/test_rewrite.py、tests/test_memory.py、tests/test_narrative_progression.py、tests/test_card_gate.py（LLM 序列适配合规调用）
- **风险**：低。不新增 Agent、不改 schema、不改变任何既有判定。真机审计 Book #8 Ch1-6（7 次调用，控制成本）：**Ch3 发现 1 处 information_hidden 泄露**（A-036 具体内容经对白+旁白确定兑现，P1 Consistency 未捕获——Compliance 与 Consistency 互补价值得到验证）；其余 5 章通过；无正常文学表达误杀（推测句/假设语气/视觉关联均正确放行）。已知盲区：Ch6 便签"越写伏笔内容"不在 Compliance 范围（检查只判"缺失"不判"越写"），仍由 Consistency 捕获。
- **测试**：131/131 全绿（原 108 项全部保持 + 新增 23 项）。

## 2026-09-10 · V2.3 第二阶段（Narrative Progression）

- **内容**：Editor 主评审新增 9 个 Narrative Progression 诊断字段：state_changes / relationship_changes / knowledge_changes（protagonist/reader/other_characters 三分）/ irreversible_consequences / narrative_progression_score / story_state_advanced / story_state_advance_reason / chapter_function（primary+secondary，8 枚举）/ power_dependency（high/medium/low/none）。Prompt 引入"删除本章测试"作为推进判定方法；四类增量按 chapter_function 分工、不强制齐全；确立"重复不是问题，没有叙事增量才是问题"；与 Novelty 严格划界（novelty=相对近期章节的重复模式，NP=本章结束后故事状态的绝对推进）。Chapter Memory 新增 narrative_progression 子对象（仅记事实、不含评分），经 memory_context 自动注入下一章 Outline/Writer/质检/一致性。need_rewrite 与 REWRITE_SCORE_THRESHOLDS 完全未动，NP 仅作诊断与审计数据，不构成 Gate。代码对全部新字段保守 setdefault 兜底（缺失按"无推进证据"处理）。
- **文件**：prompts/editor.yaml、agents/editor_agent.py、tests/test_narrative_progression.py（新增）
- **风险**：低。不新增 Agent、不改 schema、不改 pipeline 编排、不改任何阈值；旧测试零改动。已知张力：power_dependency 暂不参与判定，power_system_score 阈值 65 未变（真机 Ch6 power=55 仍触发 2 次重写且未能拉升，与已知问题 #3 同源）。
- **测试**：108/108 全绿（新增 10 项）。真机验证 Ch6（Book #8）：novelty=62 / NP=84 明确区分，四类增量具体可验证，无六类误判；Ch7 因 Ch6 Consistency 硬冲突（Writer 泄露便签具体内容，已知问题 #4 新案例）未产出，经确认停止验证。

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
