# 项目状态（新会话先读这里；每次阶段完成后更新）

## 当前版本

**V2.3 第二阶段（Narrative Progression）** — 交付于 2026-09-10，108/108 测试全绿，真机验证 Ch6 单样本通过（Ch7 因已知问题 #4 阻断，经确认停止验证）。

## 已完成功能（按里程碑）

| 版本 | 内容 |
|---|---|
| V1 | 选题→Bible→章卡→写作→审稿→一致性→导出 全流程 CLI |
| V2.1 | Editor 审稿闭环：定点重写（≤2 次）+ 版本对比取舍 |
| V2.2 | 结构化 Chapter Memory（reviews 表）+ Novelty 检查 + 连续多章生产（produce_next_chapter） |
| V2.2.1 | Outline 能力/机制边界规则（规则 12/13）；以"重复是否有增量"取代机械去重 |
| V2.3 P1 | **Card Gate**（章卡质检，Writer 前拦截）+ DeepSeek 网络重试 + JSON 截断重试 |
| V2.3 P2 | **Narrative Progression**：Editor 推进诊断 9 字段（状态/关系/知识/不可逆后果/推进分/chapter_function/power_dependency）+ "删除本章测试"判定 + novelty/NP 划界 + Chapter Memory narrative_progression 子对象 |

## 最近一次修改（2026-09-10，V2.3 P2）

- Narrative Progression：`prompts/editor.yaml`（主评审 +9 诊断字段与判定纪律、memory 模板 +narrative_progression 子对象）、`agents/editor_agent.py`（run/remember 保守 setdefault 兜底）、`tests/test_narrative_progression.py`（新增 10 项）
- need_rewrite / REWRITE_SCORE_THRESHOLDS / Card Gate / schema / pipeline 编排：零改动
- 真机验证：Book #8 续产 Ch6 成功（novelty=62 / NP=84 明确区分），Ch7 因 Ch6 Consistency 硬冲突（Writer 泄露便签内容）停止，经用户确认不再继续

## 压测基线（Book #8《情绪典当行》五章，2026-09-10）

Card Gate 五章全部放行（Ch5 章卡第 1 次被拦 3 个硬错误：未授权机制扩展/核心谜底泄露/自相矛盾，Outline 修复后第 2 次通过）；最终正文 0 硬冲突；时间锚点完整率 100%；共 64 次 DeepSeek 调用、1 次 API 重试。

## 已知问题（技术债务）

1. 篇幅偏长：五章中 2 章 >4000 字（编辑判 OVER_TARGET_BUT_ACCEPTABLE），未硬砍剧情
2. 场景级重复残留：封闭空间对峙、赵九经济施压连续 3-4 章（检测器已识别，未根除）
3. 不依赖能力的章节 power 分偏低：Ch3 power=15、Ch6 power=55（power_dependency=medium），均重写 2 次未能拉升；power 阈值 65 未变（V2.3 P2 决策：NP/power_dependency 仅诊断，不软化阈值）
4. Writer 执行纪律：曾用内心独白写确定结论句泄露 information_hidden；**Ch6 新案例**——章卡规定便签"只写有字不写具体内容"，正文写出完整内容导致 Consistency 硬冲突、Ch7 停止（规则已强化但仍有违例，需继续观察）
5. Consistency 分钟级时间差曾误判硬冲突（纪律表述已对齐，需继续观察）
6. git 已有基线提交 0b97049（V2.3 P1）；P2 改动尚未提交，待人工确认后按阶段提交

## 下一阶段候选（V2.4 未定）

Writer 执行纪律治理（#4 再次出现，优先级最高）/ power 阈值与 power_dependency 联动评估 / 真机验证样本 B（relationship/negotiation 章节的 NP 表现，Ch7 未验证）/ Consistency 判定精度 / 篇幅控制 / 场景级重复治理。

## 当前重要决策（长期有效）

- **Card Gate 不是创作警察**：只拦逻辑上未经授权的东西与明显结构机械复制；发动机/Hook 重复只反馈不 FAIL
- **重复容忍分层**：人物特征/意象 > 能力机制 > 场景/冲突 > 章节发动机 > 结尾 Hook（越靠后越需警惕）
- **时间判定是网文标准**：真正矛盾才硬失败，分钟级出入是 warning
- **检查标准不可为通过率妥协**（V2.2.1 起）
