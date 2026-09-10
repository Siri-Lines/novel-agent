# 项目状态（新会话先读这里；每次阶段完成后更新）

## 当前版本

**V2.4 Phase A（Card Compliance 观测性检查）** — 交付于 2026-09-10，131/131 测试全绿，真机审计 Book #8 全部 6 章。

## 已完成功能（按里程碑）

| 版本 | 内容 |
|---|---|
| V1 | 选题→Bible→章卡→写作→审稿→一致性→导出 全流程 CLI |
| V2.1 | Editor 审稿闭环：定点重写（≤2 次）+ 版本对比取舍 |
| V2.2 | 结构化 Chapter Memory（reviews 表）+ Novelty 检查 + 连续多章生产（produce_next_chapter） |
| V2.2.1 | Outline 能力/机制边界规则（规则 12/13）；以"重复是否有增量"取代机械去重 |
| V2.3 P1 | **Card Gate**（章卡质检，Writer 前拦截）+ DeepSeek 网络重试 + JSON 截断重试 |
| V2.3 P2 | **Narrative Progression**：Editor 推进诊断 9 字段（状态/关系/知识/不可逆后果/推进分/chapter_function/power_dependency）+ "删除本章测试"判定 + novelty/NP 划界 + Chapter Memory narrative_progression 子对象 |
| V2.4 PA | **Card Compliance**（正文 vs 章卡执行边界，只留痕不做 Gate）：三档 hidden 判定 + 确定性越权扫描 + 节拍兑现；Writer 注入隐藏信息执行边界 |

## 最近一次修改（2026-09-10，V2.4 Phase A）

- Card Compliance：`prompts/editor.yaml`（compliance 模板）、`agents/editor_agent.py`（check_card_compliance + 结构预检）、`prompts/writer.yaml` + `agents/writer_agent.py`（隐藏信息执行边界渲染）、`core/pipeline.py`（edit_chapter 首次评审前调用，只留痕）、`main.py`（run 报告字段）、`tests/test_card_compliance.py`（新增 23 项）及 4 个既有测试文件的 LLM 序列适配
- 零改动：need_rewrite / 阈值 / Card Gate / schema / 状态机 / Editor 评分 / Consistency 判定
- 真机审计（Book #8 Ch1-6，7 次轻量调用）：Ch3 发现 1 处 information_hidden 泄露（P1 Consistency 未捕获）；其余 5 章通过；无文学表达误杀

## 压测基线（Book #8《情绪典当行》五章，2026-09-10）

Card Gate 五章全部放行（Ch5 章卡第 1 次被拦 3 个硬错误：未授权机制扩展/核心谜底泄露/自相矛盾，Outline 修复后第 2 次通过）；最终正文 0 硬冲突；时间锚点完整率 100%；共 64 次 DeepSeek 调用、1 次 API 重试。

## 已知问题（技术债务）

1. 篇幅偏长：五章中 2 章 >4000 字（编辑判 OVER_TARGET_BUT_ACCEPTABLE），未硬砍剧情
2. 场景级重复残留：封闭空间对峙、赵九经济施压连续 3-4 章（检测器已识别，未根除）
3. 不依赖能力的章节 power 分偏低：Ch3 power=15、Ch6 power=55（power_dependency=medium），均重写 2 次未能拉升；power 阈值 65 未变（V2.3 P2 决策：NP/power_dependency 仅诊断，不软化阈值）
4. Writer 执行纪律：曾用内心独白写确定结论句泄露 information_hidden；**Ch6 新案例**——章卡规定便签"只写有字不写具体内容"，正文写出完整内容导致 Consistency 硬冲突、Ch7 停止；**Ch3 历史泄露**——Compliance 真机审计发现 A-036 具体内容经对白+旁白确定兑现（P1 Consistency 未捕获）。规则已强化但仍有违例
5. Consistency 分钟级时间差曾误判硬冲突（纪律表述已对齐，需继续观察）
6. Compliance 已知盲区：只判节拍"缺失"不判伏笔"越写"（Ch6 便签过写仍由 Consistency 捕获）
7. git：基线 0b97049（P1）、775a65a（P2）已提交；V2.4 Phase A 改动未提交，待人工确认

## 下一阶段候选（V2.4 Phase B 未定）

Phase B 决策（合规失败是否接入重写反馈闭环——需先积累 10-20 章真实数据）/ Writer 执行纪律治理（#4 优先级最高）/ power 阈值与 power_dependency 联动评估（等数据）/ 真机验证样本 B（relationship/negotiation 的 NP 表现）/ Consistency 判定精度 / 篇幅控制 / 场景级重复治理。

## 当前重要决策（长期有效）

- **Card Gate 不是创作警察**：只拦逻辑上未经授权的东西与明显结构机械复制；发动机/Hook 重复只反馈不 FAIL
- **重复容忍分层**：人物特征/意象 > 能力机制 > 场景/冲突 > 章节发动机 > 结尾 Hook（越靠后越需警惕）
- **时间判定是网文标准**：真正矛盾才硬失败，分钟级出入是 warning
- **检查标准不可为通过率妥协**（V2.2.1 起）
