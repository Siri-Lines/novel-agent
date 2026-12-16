# 项目暂停说明（2026-12-16）

**状态：已停止主动开发。**

本项目曾尝试通过多 Agent 协作、Story Bible、章节记忆、Card Gate、AI 审稿与一致性检查等机制，改善 AI 长篇小说的生产质量。但经过实际创作与多轮迭代，仍存在两个决定性问题：

1. **长期一致性无法可靠保证**：随着故事推进，人物、设定、时间线、伏笔与前文事实之间仍可能发生冲突，现有检查与记忆机制没有从根本上解决长篇连续性问题。
2. **生成内容同质化严重**：即使增加选题分析、重复检测和文风约束，作品仍容易落入模型常见的叙事套路，缺乏足够的原创性与真正属于作品自身的创造力。

因此，项目停止继续开发。当前代码与历史实验记录予以保留，不再将已有功能描述为已经解决上述问题，也不承诺后续恢复开发。

---

# 项目状态（新会话先读这里；每次阶段完成后更新）

## 当前版本

**V2.10（超限拆章 + Book #9 对齐 9 小章 + Ch10 续写成功，2026-09-12 完成）** — ①**拆章规则**：用户裁决"超出字数拆章规则嵌入、保有连贯性、全书由 6 章变 9 小章"。机制=压缩优先、拆章兜底：edit_chapter 在压缩/重写后终版仍超硬上限（max_words×1.15=4025 字）时触发 writer.split（split_system 核心纪律"只拆不改"，拆分点选自然断点，上半章收悬念、下半章不回顾、心理两侧分布），`---SPLIT---` 标记校验（恰一个、两侧非空、各 ≤ 硬上限、小侧 ≥ 大侧 50%）+ Editor 合并重审 + 变差回退；_apply_split 插入（下）行并将后续章号上移；produce_next_chapter 上下部分分别过一致性/记忆/新鲜度（check_consistency_multi 阶段只推进一次）；cmd_run 改 while 循环按 DB MAX(chapter_no) 推进。config: writing.split_on_over=true。②**DB 对齐**：align9 脚本（备份 bak_20260912_align9）把手工修订的 4-6 章拆为 9 小章连续入库。③**对齐后遗症修复**：陈旧整章记忆+错位章号标签曾致 Ch10 Card Gate 二连败（7 硬错误）；fix_memory 脚本删除陈旧评审+backfill_chapter_memory 重建 [4,6,8] 记忆；recover_stage 脚本对末章两部分跑一致性（78 分通过）恢复阶段。④**Ch10 真机成功**：Gate 第 2 次通过（仅 2 警告），《第四把钥匙》2910 字，Editor 78/钩子 72/追读 80，Consistency 72 通过，Novelty 78/medium（6 条过度模式，第 11 章将首迎 P0 重复治理硬注入）。全书 10 章已导出。**拆章路径真机未触发**（本章未超限），由 280 项单测覆盖；测试 280/280 全绿。

**V2.8（五项改进一次交付，2026-09-12 完成，用户裁决"做P0P1P2的升级"）** — 针对三大实证缺口各补一条治理/供给链路，全部零 LLM 判定优先、降级安全（检索/提取失败不阻断流程）：**P0 重复治理闭环**（core/repetition.py：Novelty overused_patterns 连续 ≥2 章 → Outline【重复治理指令】硬约束注入；连续命中模式在章卡确定性复现 → Card Gate hard error repetition_escalation，代码判定 LLM 无权推翻，有变奏降 warning）；**P1a 检索接入 + 选题两层分离**（MarketAgent 注入 DDG 检索结果 + S/A/B/C 证据纪律 prompt 重写，五档降级；verify_ideas 零 LLM 书名查重 risk/exact/near 写回 idea JSON，verify-ideas 子命令供人工核实——2026-09-12 撞名事故的机制化补丁）；**P1b 正文时间表述提取**（core/text_time.py 中文时长/跳天提取与章卡坐标算术比对，Ch7 型正文内部矛盾由 Editor 留痕+注入 problems，旧章卡兼容 skip）；**P2a 篇幅硬约束**（word_count 超 max_words×1.15 → 一次定向压缩 pass，Book #9 三章 4342/4263/3719 型超卡纯算术捕获）；**P2b 文风治理**（cliche_hits≥3 或高密度低沉浸 → 一次定向文风 pass，V2.7 只诊断字段的低成本闭环）。定向 pass 统一约束：确定性触发、一次机会、变差回退、不占 MAX_REWRITES 预算。测试 257/257 全绿（+66）。**真机效果未验证**——Book #9 Ch4+ 续写时观察：重复模式复刻率、Outline 指令遵守率、verify-ideas 查重命中率、篇幅达标率、cliche_hits 数据。

**V2.7（写作纪律三层加固，2026-09-11 完成，用户裁决"都做"三策略）** — 针对 W3 暴露的两大瓶颈（时间纪律漏网、Ch10 式 Outline 时间推理失败）与 V2.6 收敛的检索供给链瓶颈，一次交付三个阶段：①Prompt 契约重构（Writer 视角纪律/情绪外化/信息留白/时间表述规范/套话黑名单/风格基准；Outline 章卡契约边界；Editor 四个文风诊断字段，只诊断不参与重写判定）；②时间线代码化（章卡结构化时间坐标 elapsed_days/duration_hours，Card Gate 零 token 算术预检拦时间倒流；Gate 二连败输出去重最小冲突集供人工决策）；③检索基建（core/retrieval.py 工具层：缓存+重试+四后端，V2.8 已接入 pipeline；v26r 探路收尾实测：DDG 可用可解析 / Bing 可达 / 百度安全验证拦截 / 番茄直连 API 空体不可用）。测试 186/186 全绿；真机零 LLM 调用。**真机效果未验证**——Writer 视角纪律遵守率、Outline 坐标填写正确率、immersion/cliche_hits 数据均需下次真机 run 观察。

**V2.6 W3（Writer Reliability Probe，2026-09-11 完成，裁决 CONDITIONAL PASS）** — Book #8 Ch7-9 纯 Level 0 连续生产（零人工干预、干预率 0%）：hidden-info 违规 0/3（W2 的 Ch3 泄露/Ch6 过写同源风险**未复现**）；Writer 约束违规 1 次（Ch9 初稿漏执行 main_event 三节拍）被 Compliance+Editor 双捕获、重写闭环自动修复；时间锚点漂移 2 项（Ch7 正文内部"二十分钟 vs 明天午夜"矛盾、Ch9 超卡 span）未被下游捕获。**Ch10 在 Card Gate 被连续 2 次拦截（Outline 时间锚点推理失败，Writer 未调用）——生产链新瓶颈=Outline 层的章卡时间一致性随章节累积恶化**。裁决依据：轻微违规+自动修复+零人工+无同源违规复现+质量稳定=CONDITIONAL PASS；未达 PASS 因 Ch7-10 未全部生产且时间纪律有漏网。20K 商业试验是否进入由项目负责人裁决；Ch10 重试需人工决策（行状态 CARD_GATE_FAILED）。（V2.7 注：Ch10 式失败现在会输出带数字的最小冲突集；时间倒流在 Gate 前置算术层拦截。）

**V2.6 Phase A+（2026-09-11 实验完成 + 无偏复核完成，决策 CONDITIONAL）** — 跨样本实验（西幻《灰烬男爵》+修仙样本，强制盲评）：**全部有效样本（情绪典当行 +26 / 灰烬男爵 +34 / 长生剑匣 +33）B（研究组）> A 且均带戏剧性发现**。方法学污染已确认并裁定：修仙样本"青匣剑歌"系检索后反向筛选的干净书名（+25），以原名《长生剑匣》无偏重跑后 delta=+33（51→84）——落在灰烬男爵戏剧性区间，"无戏剧性对照组"不成立。**关键缺口：从未验证过"研究包平淡无奇（无决定性发现）时研究是否仍有价值"这一更常见场景**——Phase B 决策前必须补一个真正未经筛选、接受任何检索结果的干净样本。跨样本稳定提升维度=竞争识别/同质化识别/编辑决策价值/投稿价值；稿件内部诊断维度增量小。瓶颈收敛为：检索供给成本（CC 手工 30-40 分钟/样本，WB 通道不可靠）。下一步=补无戏剧性随机样本 + Automated Research Reproduction POC，均未自行启动。

**V2.6 Phase A（2026-09-11 实验完成，决策 PASS）** — 强制盲评证明：真实市场研究包使 MarketAgent 判断价值 52→78/100（10/10 维度不劣），并回答了"同名竞品已存在、该不该避名"这一纯模型知识无法回答的生死级问题；瓶颈=检索供给链。检索生产化方式待用户决策，未进入 Phase B。

**V2.6 MarketAgent Capability POC（2026-09-11 实验完成，决策 FAIL，只读实验零代码改动）** — 现有 MarketAgent 无法完成市场研究：0/7 研究能力、零证据链、输出为无来源的"看起来很专业"话术；同模型在证据纪律下诚实降级为全 C 级（瓶颈=检索层缺失，非模型能力）。最小增强提案已给出，未实施，待用户决策。

**V2.5 Phase 1-B（Consistency type-2 执行要求边界修复，2026-09-11 验收 PASS）** — 146/146 测试全绿；Card execution omission 已从 Consistency HARD 迁移至 Card Compliance（missing_required_beat 成功接管）；六类真实冲突 Recall 全部 6/6 保持；12 负样本零新增 FP。Phase 2 / 5-chapter ×3 / 30-chapter validation 均未启动，待用户决策。

前置：V2.5 Phase 1 Recall Validation（CONDITIONAL）与 V2.4 B0（Ch6 同输入 ×3 final PASS 3/3）。

前置里程碑：V2.4 Phase A（Card Compliance 观测性检查）— 交付于 2026-09-10，131/131 测试全绿，真机审计 Book #8 全部 6 章。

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
| V2.4 B0 | **Consistency 硬冲突二次确认**：初检(0.7)敏感产候选 → 确认层(0.2)逐条复核（Canonical Fact/章卡/时间锚点/能力边界/身份因果 五类直接证明），confirmed_hard 须带非空依据；fail-closed + 越界条目忽略 + 质量判断强制降级 warning；passed 只看 final hard_conflicts |
| V2.7 | **写作纪律三层加固**：Prompt 契约（Writer 视角/情绪外化/时间表述/套话黑名单 + Outline 章卡边界 + Editor 文风诊断）；时间线代码化（章卡时间坐标 + Gate 零 token 算术预检 + 二连败最小冲突集）；检索工具层 core/retrieval.py（V2.8 已接入 pipeline）+ v26r 探路收尾 |
| V2.8 | **五项治理/供给闭环**：P0 重复治理（Novelty→Outline 指令注入 + Card Gate repetition_escalation 升级路径，core/repetition.py）；P1a 检索接入（MarketAgent DDG 注入 + 证据纪律 prompt）与选题两层分离（title_check 零 LLM 查重 + verify-ideas 命令）；P1b 正文时间表述提取（core/text_time.py 与章卡坐标比对）；P2a 篇幅硬约束（超 15% 定向压缩 pass）；P2b 文风治理（cliche/密度超标定向文风 pass）；定向 pass 统一：确定性触发、变差回退、不占重写预算 |
| V2.9 | **反"文字冰冷"**：writer.yaml 铁律 14"情绪外化+心理在场"双要求（≥3 处/章，三类取二）+ 铁律 7/15 心理豁免 + 新增铁律 18 恐怖氛围三件套与铁律 19 基调连贯 + 风格基准扩至 8 组；editor.yaml 新增 psych_depth 诊断字段 + immersion 定义修正（流程文扣分）；pipeline 文风治理新增 psych_depth=low 触发、压缩 pass 保护心理节拍；rewrite_system 同步 |
| V2.10 | **超限拆章**：writer.split（split_system"只拆不改"+ `---SPLIT---` 标记）+ pipeline 拆章触发/校验/合并重审/变差回退/_apply_split 章号位移 + check_consistency_multi 多部分一致性 + produce_next_chapter 拆章记忆/新鲜度分治 + cmd_run while 循环；config writing.split_on_over |

## 最近一次修改（2026-09-12，V2.10 拆章 + Book #9 对齐与 Ch10 续写）

- prompts/writer.yaml（split_system/split_user + 铁律 14d 决策判断与动机）、prompts/editor.yaml（psych_depth 判定扩展）、agents/writer_agent.py（split）、core/pipeline.py（_split_plan/_split_parts/_run_split_pass/_apply_split/check_consistency_multi）、main.py（while 循环 + 拆章输出）、config.yaml（split_on_over: true）、tests/test_prompt_contract.py（+3）、tests/test_length_control.py（+11）
- 数据层（零 LLM 对齐 + LLM 修复）：data/align9_20260912.py（6→9 小章对齐，备份 bak_20260912_align9）、data/fix_memory_align9_20260912.py（陈旧记忆清理+重建）、data/recover_stage_align9_20260912.py（阶段恢复）
- 真机：Ch10《第四把钥匙》生产成功（13 次调用），全书 10 章导出；V2.10 拆章真机未触发（本章 2813 字未超限）

## 前次修改（2026-09-10，V2.4 Phase A）

- Card Compliance：`prompts/editor.yaml`（compliance 模板）、`agents/editor_agent.py`（check_card_compliance + 结构预检）、`prompts/writer.yaml` + `agents/writer_agent.py`（隐藏信息执行边界渲染）、`core/pipeline.py`（edit_chapter 首次评审前调用，只留痕）、`main.py`（run 报告字段）、`tests/test_card_compliance.py`（新增 23 项）及 4 个既有测试文件的 LLM 序列适配
- 零改动：need_rewrite / 阈值 / Card Gate / schema / 状态机 / Editor 评分 / Consistency 判定
- 真机审计（Book #8 Ch1-6，7 次轻量调用）：Ch3 发现 1 处 information_hidden 泄露（P1 Consistency 未捕获）；其余 5 章通过；无文学表达误杀

## 压测基线（Book #8《情绪典当行》五章，2026-09-10）

Card Gate 五章全部放行（Ch5 章卡第 1 次被拦 3 个硬错误：未授权机制扩展/核心谜底泄露/自相矛盾，Outline 修复后第 2 次通过）；最终正文 0 硬冲突；时间锚点完整率 100%；共 64 次 DeepSeek 调用、1 次 API 重试。

## Ch6 修复与 Consistency 稳定性测试（2026-09-11，结论：判定稳定性不足）

- Ch6 第三处最小正文修复（仅鉴定观察段落，3238→3337 字）：利用 Ch4 暗室比对既有事实，将现场"肉眼直接识别"改写为"凭记忆比对"（明确"鉴定早在第四章暗室做完：高倍放大镜、斜照紫外灯、二十分钟、97%+"），不新增任何设定/设备/规则/人物/机制
- 修复后：memory（11 事件，无身份断言）与 novelty（78/medium）已重生成；Card Compliance 通过（泄露 0 / 越权 0 / 缺失节拍 0）
- **Consistency 同输入连续 3 次（temperature 0.7，零重试）：Run1 = 通过（0 硬冲突）/ Run2 = 未通过（硬冲突：便签晕开"伏笔未埋设"+"签字被迫"执行偏差）/ Run3 = 未通过（硬冲突：能力越界——且锚点漂到"隔十几排座椅"的距离问题）**。三次硬冲突集合两两不相交，score 却恒为 82；修复过的能力段落仍被 Run3 升格为 HARD，先前已接受的便签修复被 Run2 升格为 HARD
- 处置：按实验纪律停止——不继续修 Ch6、不人工放行、不重试掷骰子到通过；**30 章长篇测试不启动**；V2.4 Phase B 维持暂停。完整三次结果存 data/ch6_consistency_stability_20260911.json（reviews id 139/140/141）

## V2.4 B0 实验结论（2026-09-11，Consistency 硬冲突二次确认）

- 机制：初检保持 0.7 敏感（召回），有候选时以确认模板（0.2，与 card_gate 同源先例）二次复核；无候选不触发第二次调用；不改 schema（reviews/issues JSON 存候选/确认/降级全链路）；不新增 Agent
- 测试 146/146（新增 test_consistency_confirmation.py 15 项：4 类 confirmed HARD / 质量判断降级 / 确认器否定→PASS / 禁止发明新 HARD / 无候选不触发 / fail-closed / 无依据降级 / reviews 留痕）
- **Ch6 同输入 ×3（不改正文）：raw candidates 0/2/1 仍漂移，但 confirmed HARD = 0/0/0，final PASS 3/3**——候选层漂移被确认层稳定吸收：能力越界（锚点"隔十几排座椅"）→ 降级（"仅凭颜色与记忆对应，可解释的能力表现"）；章卡信息泄露 → 降级（"内心推测未点明"）；身份暗示 → 降级（"仅细节暗示，属伏笔埋设手法"）。score 88/72/85（初检分仍波动，仅趋势观察不参与判定）
- 成本：5 次调用（3 初检 + 2 确认），0 重试。证据：data/ch6_b0_confirmation_runs_20260911.json（reviews 142/143/144）
- 已知局限：Ch6 无真实硬冲突，"不误杀真实冲突"仅由单元测试覆盖（4 类确认路径）；对已知真冲突章节的召回验证建议列入下一轮

## V2.5 Phase 1：Consistency Recall Validation（2026-09-11 实验完成，结论 CONDITIONAL）

- 样本集：18 正样本（6 类×3：3 seen 历史真冲突重建 + 3 aligned 与 prompt 具名示例同构 + 12 unseen 全新构造，污染标记三桶）+ 12 负样本（6 类×2）；每样本 3 次 raw run，零代码改动
- 结果（关键词命中经人工复核校正 5 处误标）：Raw Any 18/18=100%、Raw All 18/18=100%（run 级 54/54）——**脆冲突上初检无漂移**（Ch6 的 0/2/1 漂移集中在模糊内容上）；Confirmation Recall 50/54=92.6%；**Final Any Recall 17/18=94.4%，Final All 16/18=88.9%**；FP run 级 3/36=8.3%、样本级 2/12
- 三个发现（只记录未修）：①确认层将"章卡主事件完全未执行"以"明确执行要求被违背"条款确认为 HARD（缺席式解读）→ NEG-Q2/NEG-F2 两个负样本被升级；②TA-01 一次真实 over-downgrade：确认层以"无 Canonical 条目禁止分身"降级了 prompt 自己点名的"同一时间两处"示例（3 次中 1 次）；③CS-01 三次 over-downgrade 主因样本构造缺陷（正文自带"不对——焦虑早就典当了"自我否定），次要信号=确认层对 memory 型锚点（emotions_lost）权威性存疑
- 成本：155 次调用、0 重试、440 秒。证据：data/recall_validation_results_20260911.json（脚本 data/recall_validation_20260911.py、分析 data/recall_analysis_20260911.py）
- 结论：CONDITIONAL——Final Recall ≥90% 达标、无类型级盲区、无幻觉 HARD、seen/unseen 无崩塌（100% vs 91.7%，唯一 miss 为构造缺陷样本），但 FP 升级机制与 1 例真实 over-downgrade 存在，不宣布系统可靠；未进入 Phase 2

## V2.5 Phase 1-B：Consistency type-2 边界修复与职责迁移（2026-09-11 验收 PASS）

- **修改**：prompts/consistency.yaml 三处措辞——初检第 8 条标注"执行遗漏/未落地记 warnings，不记 hard_conflicts"；确认层依据 #2 拆掉"或明确执行要求被违背"分句，执行遗漏明确归 downgrade_warning；强制降级清单追加章卡执行遗漏条目。零代码改动（Raw Detector / 确认层组装 / fail-closed / schema / 状态机未动）。
- **边界**：Card execution requirement（main_event / opening_hook / payoff / core_conflict / next_chapter_question 未执行）≠ Card structural/factual constraint（information_hidden 泄露、时间锚点矛盾、能力边界、身份/因果链、Canonical Fact——继续保留为 HARD 依据，即使证据来自 Chapter Card）。
- **验收结果**：NEG-Q2 Consistency HARD = 0/3、NEG-F2 = 0/3（FP 消失）；**Card Compliance 成功接管**：NEG-Q2 missing_required_beat ×4、NEG-F2 ×3（passed=False），无双漏；回归 6 类全部 6/6 HARD（Canonical Fact / Time Anchor / Ability / Identity / Hidden Info / Causal-State——Causal-State 用 2 个新干净样本 CS-clean-01/02，未用 CS-01）；12 个 Phase 1 负样本 ×1 新增 FP = 0/12；146/146 tests。
- **TA-01**（Time Anchor over-downgrade，3 次中 1 次）= known weakness，deferred 未修；**CS-01** = TEST_CONSTRUCTION_PROBLEM，out of scope，未改系统适配。
- **成本**：Phase 1-B 真机调用 100 次、0 重试（NEG/正样本回归 71 + 合规/causal/12负样本 29）。证据：data/recall_validation_results_subset_{neg,pos,cs_clean,neg12}_20260911.json、data/phase1b_compliance_results.json；harness：data/recall_validation_20260911.py（+2 干净样本、--runs）、data/phase1b_compliance_check.py。
- **状态**：Decision = PASS；**不进入 Phase 2；不启动 5-chapter ×3；不启动 30-chapter validation**。

## V2.6 MarketAgent Capability POC（2026-09-11 实验完成，决策 FAIL）

- **1. 目标与范围**：验证现有 MarketAgent 能否完成真正有价值的网文市场研究（基准《情绪典当行》，豆包报告仅作 Baseline 对照、不作事实来源）。全程只读/实验先行：零生产代码改动、禁止新增 Agent、临时文件仅落 data/（git 忽略）。
- **2. 基准材料**：novels/情绪典当行/情绪典当行.md（65KB 单文件，Ch1-5 行 20-913）；豆包报告在 repo 中不存在 → 标记 Not publicly observable，其数字无法审计。
- **3. 实验 1（原样运行）**：MarketAgent.run(8) 单次真实调用 → {heat:8, audience, trends×5, differentiation×5, risks×5}，全为泛化题材话术（引用《我在秋名山开出租车》、规则类怪谈等训练记忆），零来源、零平台事实、零稿件映射（只读 DB topic/genre，不读正文）。证据：data/v26_poc_market_as_is.json。
- **4. 实验 2（无网路上限探针）**：复用同一生产路径（LLMClient.chat_json + deepseek-chat），输入 7 问研究简报 + Ch1-5 稿件简报（WB 提取，data/v26_poc_manuscript_brief_ch1_5.md），强制 S/A/B/C 证据分级 + FACT/OBSERVATION/INFERENCE 分离 → **7/7 问题整体 C 级、16/16 条陈述 C 级、confidence 全 low、零虚构来源**——模型诚实承认无检索工具无法查证（"宁缺毋假"纪律生效，未编造书名/数字/URL）。证据：data/v26_poc_exp2_no_web_upper_bound.json（脚本 data/v26_poc_exp2_upper_bound.py）。
- **5. 验证 oracle（CC WebSearch 可用，独立核查）**：①书名"情绪典当行"公开网搜仅见知乎创意写作条目，番茄平台无确认（按认识论纪律只记"本次搜索范围未发现"，不写"不存在"）；②2026 番茄都市脑洞 = 男频断层第一题材（第三方统计：6 月前 100 在读占 34.92%、3 月单日首秀 300+ 本、头部在读 79.6 万）——B 级来源（自媒体基于第三方数据平台）；③情绪典当同题材作品存在（知乎多版本短篇、《典当我的情绪之后》白咸生），均无番茄平台确认。
- **6. 七项研究能力逐项判定**（官方平台信息 / 竞品 / 公开市场数据 / 证据分级 S/A/B/C+FACT/OBSERVATION/INFERENCE/EDITORIAL JUDGMENT / 题材竞争 / 稿件商业化诊断 / 修改优先级 P0-P2）：**0/7 通过**。输出 schema 无 source/evidence 字段（prompts/market.yaml 仅 heat/audience/trends/differentiation/risks）；prompt 无证据纪律；输入不读稿件正文（仅 topic+genre）。
- **7. 证据链完整性**：外部市场证据 → 竞品 → 稿件诊断 → 修改优先级，四段全断——实验 1 连第一段都不存在。
- **8. 与通用 AI 基线对比**：实验 2 证明同模型在证据纪律下会诚实降级为全 C；现有 MarketAgent 反而更差——不带纪律输出自信话术，比"诚实的基线"更误导。不满足"对通用基线的证据严谨性优势"（PASS 必要条件）。
- **9. 豆包基线审计**：文件缺失 → 全部数字悬置，未标注 Officially verified / Community claim / Unverified / False-unsupported。
- **10. 能力差距根因**：不是模型不行，是检索层缺失——全代码库无 HTTP/web 层（三证：grep 仅见 SQLite fetch、agents/core 无网络库、MarketAgent 为单次 LLM 包装）。
- **11. 成本**：POC 共 2 次真实 API 调用、0 重试（实验 1×1、实验 2×1）。
- **12. 决策：FAIL**——0/7 能力、零证据链；"只能生成'看起来很专业'的报告"正是既定 FAIL 判据，且不具备对通用基线的证据严谨性优势。
- **13. 最小增强提案（仅提案，不实施，不新增 Agent）**：①core/retrieval.py 检索工具层（httpx + 搜索/页面抓取，作为工具层而非新 Agent）；②prompts/market.yaml 增加 S/A/B/C 分级 + FACT/OBSERVATION/INFERENCE/EDITORIAL JUDGMENT，每条结论强制带 source；③MarketAgent.run 输入读稿件前 N 章正文（不只 topic/genre）；④输出 schema 增加 sources / evidence_tier / competitor 表 / P0-P2 修改优先级；⑤不动 pipeline 编排与 Agent 注册表。
- **14. 后续建议**：提案实施与否由用户决策；实施前需确认检索 API 选型与调用成本预算。

## V2.6 Phase A：Market Evaluation Capability Experiment（2026-09-11 实验完成，决策 PASS）

- **实验问题**：真实、可追溯的外部市场研究材料，能否显著提高现有 MarketAgent 对《情绪典当行》的市场/编辑判断价值。生产代码 FROZEN（零改动）；harness 复用生产 LLMClient + market.yaml system 原文（data/v26a_phase_a_experiment.py），唯一偏离=跳过 run() 的 DB 落库。
- **设计**：A Control（无研究包）/ B Treatment（有研究包），输入严格对齐（同一 Ch1-5 简报 + DB 钩子/卖点，唯一差异=研究包注入 5286 字符）；各 20 问（定位/竞争/诊断/编辑决策/证据意识）；各 1 次真实 API 调用。Research Package：CC 手工研究 21 条（平台环境 8/竞争 5/趋势 6/核心概念 2），A 级 9 条（番茄官方书籍页直读、官方征稿公告）、C 级 12 条；Purity Check PASS（纯事实无编辑结论）。
- **结果（人工盲评，映射 SHA256 封存）**：X=A 总分 52/100，Y=B 总分 78/100，10/10 维度 B ≥ A（竞争识别 3→8、同质化识别 4→8、编辑决策价值 5→8、对投稿价值帮助 5→8）；用户选 B——"决定这本书能不能投、要不要改名避重的生死问题上，A 属于没有能力回答"。
- **关键增量**：B 发现番茄平台存在同名已完结《情绪典当行》（维一7，都市高武/都市异能）+ 起点/QQ阅读近名作品 + 母题 5 版本密度——纯模型知识无法产生的决策级事实。来源核实：QQ阅读百科页页面级核实通过；知乎条目经独立二次搜索交叉证实（页面本体 403，C 级标注正确）；B 未编造任何 package 外事实（1 处 OBSERVATION→FACT 等级漂移已记录）。
- **归因纪律**：本实验只证明"研究包+MarketAgent 有价值"，不证明 MarketAgent 自带搜索能力、Tool Calling 或 CodeBuddy 后端。
- **成本**：3 次真实 API 调用（1 次 JSON 截断重试）；研究阶段 CC WebSearch ×7 + 直连抓取 ×4。
- **状态**：Decision = **PASS**（8 项条件全过，事前承诺 6/10 vs 事后帮助度 8/10 偏差可解释）。Primary Bottleneck = 检索供给链（非模型判断力）。**未自动进入 Phase B**；检索供给方式（CodeBuddy CLI 复用 vs 进程内薄层 vs CC 手工）待用户决策。
- **证据**：data/v26a_research_package.json、data/v26a_report_A.json / v26a_report_B.json、data/v26a_blind_map.json、data/v26a_blind_X.md / v26a_blind_Y.md、data/v26a_phase_a_experiment.py。

## V2.6 Phase A+：Independent Replication Experiment（2026-09-11 实验完成，决策 PASS）

- **样本**：西幻《灰烬男爵》+ 修仙《青匣剑歌》——CC 新写样本（Ch1-5 简报，与情绪典当行同格式，data/v26ap_novel_{west,east}.json）；修仙样本因原书名《长生剑匣》与起点《长生剑匣之剑道》近名碰撞而改名（DDG 检查《青匣剑歌》零结果）→ 形成 1 戏剧样本（西幻近名《灰烬领主》占用命名空间）+ 1 无戏剧样本（修仙书名干净）的理想设计。
- **设计**：与 Phase A 同规格——生产代码冻结、A/B 唯一差异=研究包、19 问、各 1 次真实 API 调用（4 次，0 重试）、SHA256 盲化映射、事前承诺 6/10（方向预测西幻增量>修仙增量，事后证实 +34 vs +25）。研究包：CC 直研（west 9 条 / east 11 条，Purity PASS ×2）。**WB 研究通道事故**：双委托 900s 超时无产出（~513K tokens 浪费，第二个会话后台孤儿运行 54 分钟）——流程缺陷已记录，研究内容未受污染（CC 真实重研）。
- **结果（人工盲评，双样本独立封存映射：west X=A/Y=B，east X=B/Y=A；用户两次盲选均命中研究组 B）**：| 样本 | A | B | Δ |：情绪典当行 52→78（+26）；西幻 45→79（+34）；修仙 54→79（+25）。**跨样本 3/3 B>A，B 得分聚拢 78-79**。
- **关键结论**：①研究增量可跨题材复制，且**不依赖命名戏剧**——无戏剧性修仙样本的增益来自数据密度与可追溯性（最卷赛道 260-284 本/日、实名竞品在读、平台激励渠道），用户选择理由即"数据密度和来源可追溯性明显更强"；②稳定提升维度=竞争识别/同质化识别/编辑决策价值/投稿价值（+3~+6）；稿件内部诊断维度增量小（+1~+2，修仙卖点判断 B 反低 1 分）——市场研究管不了稿件内功，与 Phase A 一致；③A 组系统性缺陷三样本复现：无来源联想式竞品（贵族法则/奥术神座/开局签到荒古圣体）+ 标注自相矛盾（FACT/B 配"无来源"）；④Decision-Relevant 利用率 82-100%（west 9/9，east 约 9/11，巅峰榜数据未被消费）。
- **状态**：原 Decision = PASS，**2026-09-11 晚降级 CONDITIONAL，无偏复核后维持 CONDITIONAL**。复核过程：原名《长生剑匣》同稿件/同 harness/同问题集重跑（戏剧性发现如实保留：番茄《长生匣》页面级核实、古龙《长生剑》意象百科级、起点《长生剑匣之剑道》单一快照级未获二次证实——研究组标注 FACT/A+未证实 的矛盾已记录为标注瑕疵）→ 人工盲评 A=51/B=84，**delta=+33**，落在灰烬男爵（+34）戏剧性区间，显著偏离青匣剑歌（+25）→ 对照组筛选污染成立。**裁定：维持 CONDITIONAL，不恢复 PASS**。未验证场景：研究包平淡无奇（无决定性发现）时研究是否仍有价值——全部有效样本均带戏剧性发现，需一个真正未经筛选、接受任何检索结果的随机干净样本补测。Primary Bottleneck 收敛为**检索供给成本**：CC 手工 30-40 分钟/样本不可规模化，WB 通道超时不可靠。**下一步 = 补无戏剧性随机样本 + Automated Research Reproduction POC，均未自行启动**；检索架构/生产接入仍冻结。
- **路径偏差记录**：A/B harness 未经过 MarketAgent.run()（复用生产 prompt 原文+生产 LLM 路径），执行审计后用户裁决继续（选项 A）——该标记保留至任何生产化决策时重新审视。
- **证据**：data/v26ap_novel_{west,east}.json、data/v26ap_package_{west,east}.json、data/v26ap_phase_aplus_experiment.py、data/v26ap_report_{west,east}_{A,B}.json、data/v26ap_blind_map.json、data/v26ap_blind_*.md。

## V2.7 交付详情（2026-09-11，三阶段一次完成，测试 186/186）

- **阶段 1 策略 2（Prompt 契约）**：writer.yaml 铁律 13-17（视角纪律/情绪外化/信息留白/时间表述规范/套话黑名单）+ 情绪外化正反对照风格基准；rewrite_system 同步纪律；outline.yaml 铁律 14（章卡只约定"发生什么"）；editor.yaml 四个文风诊断字段（immersion_score / narration_density / cliche_hits / pov_violations——**只诊断不参与 need_rewrite**）+ 视角/情绪外化/时间表述检查要点。风格基准为 CC 撰写的方向性示例，用户可随时替换为认可选段（替换时注意保留"反例/正例"结构）。
- **阶段 2 策略 1（时间线代码化）**：章卡新增 elapsed_days（故事开始至本章开始天数）/ duration_hours（本章持续小时），存 chapter_card JSON——不动 schema、不触碰 story_bible（铁律 #2 完好）。core/timeline.py 纯算术：倒流/非数值/非正时长 → Card Gate 结构化预检 hard error（带数字与修法）；跳时间不报错（网文惯例）；旧格式章卡（无坐标字段）兼容跳过。CardGateFailedError.conflict_summary = 两次尝试 hard_errors 去重合并的最小冲突集，main.py run 输出。**正文内时间表述提取（Ch7 类正文内部矛盾）未实现**——Writer 时间表述规范（阶段 1）+ Editor 时间表述检查要点先行覆盖，正文级代码化列为 V2.8 候选。
- **阶段 3 策略 3（检索基建）**：core/retrieval.py 工具层（httpx、TTL 缓存、指数退避重试、ddg/bing/baidu/fanqie_author 四后端；**非 Agent、未接入 pipeline、生产接入冻结维持**）。**v26r 探路实测（2026-09-11 晚，只读 HTTP 零 LLM token）**：DDG html 端点 200 且正则可解析（返回番茄/起点/QQ阅读书籍页链接）；Bing 200 可达；百度返回安全验证页（反爬拦截，不可用）；番茄 author/reading 两个直连 API 200 但空体（len=0，不可用）→ **当前唯一可靠后端=DDG，已设为默认**。证据：data/v26r_backend_probe_results_20260911.txt。
- **选题两层分离（设计记录，未实现）**：现状 IdeaAgent 一次生成 topic+hook+卖点，选题的"市场验证"与"创意生成"混在一起。设计方向：创意生成（IdeaAgent）→ 检索验证（工具层查重名/竞品密度）→ 人工选定，验证层复用 RetrievalClient 而非新 Agent。是否实现待用户决策，未自行启动。

## Book #9 续写 Ch4-6 真机运行（2026-09-12，V2.8 后首次真机生产）

- **产出**：第 4 章《更衣室的门》3777 字 / 第 5 章《空号回音》4789 字 / 第 6 章《档案室四十六分》4275 字，合计 12,841 字（用户要求 10K）；全书 6 章已重新导出 novels/规则怪谈：死者的笔迹/。质量逐章向好：Ch6 总分 82、钩子 88、追读 92、沉浸感 80（Ch4 76 / Ch5 74-78）。
- **V2.8 真机生效证据**：①P2a 压缩 pass 三章全部触发（初稿 5059→4789、5056→4274 等，Ch5 终版即 compress_1）——但 Ch5/Ch6 压缩后仍 OVER_TARGET，单次压缩对深层水字数不够，Editor 判定照旧；②P0 检测层全开——Card Gate 对三章均给出 repetition_risk warning（发动机同构/老周收尾/痕迹反推连续 3-4 章），Ch6 Novelty 重复风险 high + 5 条过度模式点名（老周关键节点透露、空号照片章末 Hook、公交站台自拍照机制复制等），第 7 章将首次接受连续两章命中的【重复治理指令】硬注入与 Gate 升级路径检验；③P1b 时间检查以 Gate warning 形式指出 Ch6 站台→出租屋过渡缺失。
- **Consistency 真机捕获隐藏信息泄露**：Ch6 老周台词"第二行字里有他的名字"违反章卡 information_hidden（镜面第二行水汽字指向）——Ch3/Ch6 同源违规模式再现，本次被一致性检查确定性捕获并停止生产。CC 最小修复（改为"他只说了一句——那行字，别看完"，不泄露内容、不新增设定）后复检通过（82 分，0 硬冲突）。
- **新暴露问题**：①Outline 偶发漏字段（Ch6 首次尝试缺 protagonist_emotion，重试成功）——LLM JSON 稳定性老问题，未修；②本机系统代理（127.0.0.1:7890）未运行时 DeepSeek 直连被拒，需以无代理环境运行（env -u HTTP_PROXY 等）。
- **成本**：约 50 次 LLM 调用、1 次网络重试、1 次 Outline 漏字段失败重试。运行数据在 reviews 表（Ch4-6 各 agent 完整留痕）。

## Book #9 对齐 9 小章 + Ch10 续写（2026-09-12，V2.10 后真机）

- **对齐**：手工修订的 4-6 章按（上）（下）拆为 9 小章入库（章号 1-9 连续，备份 bak_20260912_align9）；导出稿与 DB 一致。
- **事故与修复**：首次 Ch10 run 在 Card Gate 二连败（7 硬错误）——根因=（上）章保留拆分前整章记忆且章号标签错位（1,2,3,4,5,6,5,7,6,9），误导 Outline。修复=删陈旧 memory/novelty 评审 + backfill_chapter_memory 重建 [4,6,8] + 删 Ch10 残留行 + 阶段恢复（末章两部分一致性 78 分通过）。
- **Ch10《第四把钥匙》**：Gate 第 2 次通过（修复后仅 2 警告）；写作 2910 字符（重写 1 次）；Editor 78/AI味 82/钩子 72/追读 80，2813 字 NORMAL；Consistency 72 通过 0 硬冲突；Novelty 78/medium。全书 10 章、约 34,000 字已导出。共 13 次 LLM 调用、0 网络重试。
- **遗留观察**：①第 11 章将首次接受 P0 重复治理【硬注入】与 Gate repetition_escalation 检验（6 条过度模式已连续多章：更衣室镜子/碎片拼图/林薇门口提示/空号消息/老周传信/工牌焦痕）；②V2.10 拆章路径真机未触发；③V2.9 心理在场（含决策判断与动机）在 Ch10 的实际密度待人工抽读确认。

## 已知问题（技术债务）

1. 篇幅偏长：五章中 2 章 >4000 字（编辑判 OVER_TARGET_BUT_ACCEPTABLE），未硬砍剧情
2. 场景级重复残留：封闭空间对峙、赵九经济施压连续 3-4 章（检测器已识别，未根除）
3. 不依赖能力的章节 power 分偏低：Ch3 power=15、Ch6 power=55（power_dependency=medium），均重写 2 次未能拉升；power 阈值 65 未变（V2.3 P2 决策：NP/power_dependency 仅诊断，不软化阈值）
4. Writer 执行纪律：曾用内心独白写确定结论句泄露 information_hidden；**Ch6 新案例**——章卡规定便签"只写有字不写具体内容"，正文写出完整内容导致 Consistency 硬冲突、Ch7 停止；**Ch3 历史泄露**——Compliance 真机审计发现 A-036 具体内容经对白+旁白确定兑现（P1 Consistency 未捕获）。规则已强化但仍有违例
5. Consistency 分钟级时间差曾误判硬冲突（纪律表述已对齐，需继续观察）
6. Compliance 已知盲区：只判节拍"缺失"不判伏笔"越写"（Ch6 便签过写仍由 Consistency 捕获）
7. git：V2.4 Phase A 已提交（3c7503e）；V2.4 B0 代码与 V2.5/V2.6 文档于 2026-09-11 工程收尾时补提交（生产逻辑零改动）
8. **Consistency 判定不稳定（2026-09-11 实测，系统级发现）**：同输入 ×3 复检 hard_conflicts 完全漂移（0 → 便签伏笔+签字被迫 → 能力越界），score 恒定 82；temperature 0.7 下硬/软边界随机翻转，同一段落跨运行 WARN↔HARD 摇摆。**B0 二次确认已实施并实验通过（final HARD 0/0/0）；候选层仍漂移（0/2/1），确认层吸收方差——机制生效但候选漂移本身仍是观察项**

## V2.8 改进候选（2026-09-11 Book #9 真机验证后裁决立项 → **2026-09-12 全部五项实施完成**，交付详情见 CHANGELOG 与本文件"当前版本"节）

**当日追加交付 2——撞书名事故与重定位（2026-09-12 零点裁决）**：用户发现番茄已有同书名小说。检索实证为**设定级同质化**而非仅书名撞车：番茄《在殡仪馆上夜班，规则竟全是真的》（主角同名陈默）、《规则怪谈：我在殡仪馆中当守夜人》（154 章完结，前法医+停职+百年祭祀逐点重合）等至少 5 本同引擎竞品；"法医+尸检解规则"引擎另有《尸语规则》《法医破规则》等 5+ 本；连"别数"钩子都是品类通用件。诊断=IdeaAgent 无检索，选题回归 LLM 训练分布众数（V2.6 A+ 对照组污染的同款病灶生产版）。**用户裁决**：差异化方向="造规则端+遗愿委托"合并（规则=死者临终意志凝结的遗愿/委托/残句，轮回司伪造死者笔迹收割真遗愿，池聿以尸检+文书检验双线取证识破伪造）——命名空间也有先行者（台版《規則遺書》主角亦名陳默、《遗物整理师》"执念凝规则"），最终以"文书检验/笔迹鉴定"（法医真实学科、竞品空白）拧紧差异化。书名改**《规则怪谈：死者的笔迹》**（检索零同名），主角改**池聿**（聿=笔的本字，"池"=墨池，与书名深意闭环；检索零撞车）。已执行：全库 243 行文本替换（books/chapters/reviews/characters/locations/events/facts/plot_threads）、story_bible premise 重写（遗愿委托+笔迹伪造+文检引擎）、主角 description 补文书检验专长、blurb 加"笔迹与死者签名同手"钩子（316 字）、重新导出 novels/规则怪谈：死者的笔迹/。备份 data/novel_agent.db.bak_20260912_rename（陈默→池聿 迁移前）。零 LLM 调用。**第 1-3 章正文不返工**（伏笔天然兼容新设定：周明残句=真遗愿残句、苏晴意识=真遗愿具象、轮回司=伪造方），第 4 章起按新 premise 续写。

**当日追加交付（用户明确要求）——简介升级**：IdeaAgent 选题输出新增 blurb 字段（120-250 字网文简介规范：场景化悬念钩子开篇/卖点具象化/直接引用规则台词片段/留白截断收尾），Publisher 导出优先 blurb（保留换行）、旧数据回退 hook；Book #9 已补写简介并重新导出（简介为 CC 撰写的方向性文案，可随时替换）。测试 191/191。

按证据强度排序（依据：Book #9《规则怪谈：我在殡仪馆上夜班》3 章 12,324 字验证 + V2.6 A/B 实验）：

1. **P0 Novelty → Outline 反馈闭环**：Novelty 连续三章抓出同一组重复模式（尸检推断电击/老周酒桌/林薇门口提示），结构相似度 58→65 爬升，do_not_repeat 注入未能阻止 Ch3 复刻三模式——检测层报警但无治理链路。方向：overused_patterns（连续 ≥2 章）硬性注入下一章 Outline gate_feedback 级指令；"连续 3 章复刻"在 Card Gate 建 warning→hard 升级路径。
2. **P1 检索接入 MarketAgent + 选题两层分离**：实证依据①MarketAgent 生产版（LLM 内省、无检索）给不出任何收益数据（付费率/订阅/供需），Book #9 悬疑论证全靠会话外挂真实检索补数；②V2.6 A/B/A+ 检索研究包增量 +25~+34 分。基建已就位（core/retrieval.py，DDG 唯一可靠后端已验证）未接入。方向：MarketAgent 增加检索调用位 + IdeaAgent 生成 → 检索查重名/竞品密度 → 人工选定。
3. **P1 正文内时间表述提取**：章卡级时间算术已闭环（Book #9 验证 0.18→0.263 严格递增），但正文内部时间矛盾（Ch7 型"二十分钟 vs 明天午夜"）仍是盲区。方向：轻量步骤提取正文时间表述 → 与章卡坐标代码比对。
4. **P2 篇幅控制**：Book #9 三章全部 OVER_TARGET（4342/4263/3719 vs 上限 3500），Editor 判可接受但长期稀释完读率。
5. **P2 文风诊断治理闭环**：cliche_hits / narration_density（V2.7 新增）只诊断不触发动作，可设计"套话超标 → 定点重写"低成本闭环。

## 下一阶段候选（V2.4 Phase B 未定）

B0 后续验证（已知真冲突章节的召回验证——证明二次确认不误杀真实冲突）（已于 V2.5 Phase 1 + Phase 1-B 完成：六类 6/6 保持 HARD）/ Phase B 决策（合规失败是否接入重写反馈闭环——需先积累 10-20 章真实数据）/ Writer 执行纪律治理（#4）/ power 阈值与 power_dependency 联动评估（等数据）/ 真机验证样本 B（relationship/negotiation 的 NP 表现）/ 篇幅控制 / 场景级重复治理。

## data/ 在途产物盘点（2026-09-11 工程收尾，非实验结论）

- `data/v26w_sample_draw.json`：V2.6 W1 的抽样随机化留痕（seed=2026-09-11T20:33:33，候选=book7/book8 前三章，奇偶抽取→book8）。W1-W3 结论均已入 CHANGELOG；此文件为抽样过程证据，此前未列入实验证据清单，予以补记。
- `data/v26r_backend_probe.py`：检索后端可用性探测临时脚本（DDG / Bing / 百度 / 番茄 API），对应 V2.6 A+ 收敛出的"检索供给链"瓶颈的**前置探路**。无运行记录、无实验结论入档，性质=未完成探路；是否继续、何时继续由项目负责人决定。
- 以上文件均在 git 忽略的 `data/` 内，本次收尾仅记录、不删除、不改动内容。

## 当前重要决策（长期有效）

- **Card Gate 不是创作警察**：只拦逻辑上未经授权的东西与明显结构机械复制；发动机/Hook 重复只反馈不 FAIL
- **重复容忍分层**：人物特征/意象 > 能力机制 > 场景/冲突 > 章节发动机 > 结尾 Hook（越靠后越需警惕）
- **时间判定是网文标准**：真正矛盾才硬失败，分钟级出入是 warning
- **检查标准不可为通过率妥协**（V2.2.1 起）
