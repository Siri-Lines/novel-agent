# 项目状态（新会话先读这里；每次阶段完成后更新）

## 当前版本

**V2.3 第一阶段（Card Gate）** — 交付于 2026-09-10，真机压测通过。

## 已完成功能（按里程碑）

| 版本 | 内容 |
|---|---|
| V1 | 选题→Bible→章卡→写作→审稿→一致性→导出 全流程 CLI |
| V2.1 | Editor 审稿闭环：定点重写（≤2 次）+ 版本对比取舍 |
| V2.2 | 结构化 Chapter Memory（reviews 表）+ Novelty 检查 + 连续多章生产（produce_next_chapter） |
| V2.2.1 | Outline 能力/机制边界规则（规则 12/13）；以"重复是否有增量"取代机械去重 |
| V2.3 P1 | **Card Gate**（章卡质检，Writer 前拦截）+ DeepSeek 网络重试 + JSON 截断重试 |

## 最近一次修改（2026-09-10）

- Card Gate：`agents/card_gate.py`（新增）、`core/pipeline.py`（`_outline_with_gate`）、`prompts/card_gate.yaml`（新增）、`prompts/outline.yaml`（质检反馈段）
- LLM 重试：`core/llm.py`（网络错误指数退避重试 ≤2 次；chat_json 截断时 4 倍 max_tokens 重试一次）
- 压测驱动修复：`prompts/writer.yaml`（information_hidden 禁止结论句）、`prompts/consistency.yaml`（分钟级时间差归 warning）
- 工程化整理：新增 CLAUDE.md / PROJECT_STATUS.md / ARCHITECTURE.md / AI_CONTEXT.md / CHANGELOG.md；测试替身收敛到 tests/fakes.py；删除 memory/ 空包；README 重写

## 压测基线（Book #8《情绪典当行》五章，2026-09-10）

Card Gate 五章全部放行（Ch5 章卡第 1 次被拦 3 个硬错误：未授权机制扩展/核心谜底泄露/自相矛盾，Outline 修复后第 2 次通过）；最终正文 0 硬冲突；时间锚点完整率 100%；共 64 次 DeepSeek 调用、1 次 API 重试。

## 已知问题（技术债务）

1. 篇幅偏长：五章中 2 章 >4000 字（编辑判 OVER_TARGET_BUT_ACCEPTABLE），未硬砍剧情
2. 场景级重复残留：封闭空间对峙、赵九经济施压连续 3-4 章（检测器已识别，未根除）
3. Ch3 不使用能力的章节 power_system_score=15，重写 2 次未能拉升（Editor 评分口径问题）
4. Writer 执行纪律：曾用内心独白写确定结论句泄露 information_hidden（规则已强化，需继续观察）
5. Consistency 分钟级时间差曾误判硬冲突（纪律表述已对齐，需继续观察）
6. git 仓库零提交（无历史版本回退能力）

## 下一阶段候选（V2.3 第二阶段，未定）

Writer 执行纪律治理 / Consistency 判定精度 / 篇幅控制（拆章策略）/ 场景级重复治理 / 首次 git 提交与分支规范。

## 当前重要决策（长期有效）

- **Card Gate 不是创作警察**：只拦逻辑上未经授权的东西与明显结构机械复制；发动机/Hook 重复只反馈不 FAIL
- **重复容忍分层**：人物特征/意象 > 能力机制 > 场景/冲突 > 章节发动机 > 结尾 Hook（越靠后越需警惕）
- **时间判定是网文标准**：真正矛盾才硬失败，分钟级出入是 warning
- **检查标准不可为通过率妥协**（V2.2.1 起）
