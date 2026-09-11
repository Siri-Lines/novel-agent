# 变更记录

格式：日期 / 版本 / 修改内容 / 涉及文件 / 风险 / 测试结果。

## 2026-09-12 · V2.8-1（Book #9 撞名事故处置：重定位 + 全库重命名，零 LLM）

- **内容**：用户发现番茄已有同书名小说，检索实查确认**设定级同质化**（书名/主角名陈默/法医解规则引擎/"别数"钩子均撞，竞品 5+ 本，其中 154 章完结作品 premise 逐点重合）——根因=IdeaAgent 无检索、选题回归训练分布众数。用户裁决：差异化="造规则端+遗愿委托+文书检验"（规则=死者遗愿凝结，轮回司伪造笔迹收割，池聿尸检+文检双线取证）；书名《规则怪谈：死者的笔迹》（检索零同名）；主角池聿（聿=笔本字，池=墨池，与书名闭环，检索零撞车）。执行：全库 8 表 243 行"陈默→池聿"文本替换（先备份 data/novel_agent.db.bak_20260912_rename）；story_bible premise 重写；主角 description 补文书检验专长；blurb 加笔迹钩子（316 字）；重新导出并删除旧书名目录。第 1-3 章正文不返工（伏笔天然兼容），第 4 章起按新 premise 续写。选题查重缺口记入 V2.8 P1（IdeaAgent 生成前 DDG 书名+设定查重）。
- **文件**：PROJECT_STATUS.md、CHANGELOG.md；data/novel_agent.db（重命名迁移，运行时数据不入库）、novels/规则怪谈：死者的笔迹/（重新导出）。生产代码零改动。
- **风险**：低-中。①全库字符串替换含 reviews 审计留痕（历史评分针对"陈默"文本记录已同步换名，审计语义不变但非原始产出——备份可回滚）；②旧 3 章正文中"规则纸条"叙事未显式包含"遗愿/笔迹伪造"设定，第 4 章需先以章卡形式落"笔迹发现"转折事件；③池聿为冷僻名，Reader/Writer prompt 无影响（名字经 Bible 注入）。
- **测试**：191/191 全绿（生产代码零改动）。真机零 LLM 调用。
- **补漏（同日）**：全字符复扫发现第 1 章苏小晚对主角的称呼"老陈"漏网（首轮只替换"陈默"全名，NPC 称呼未覆盖）——已改为"池哥"，Book #9 全库"陈"字符清零后重新导出；其他书（#2/#4 情绪典当行系列的陈伯/陈医生）属各自书籍角色，不在迁移范围。

## 2026-09-11 · V2.8-0（简介升级：IdeaAgent blurb 字段 + Publisher 渲染）

- **内容**：用户指出简介字数太少不够吸引眼球——根因是简介=IdeaAgent 的 hook（prompt 明确定义为"一句话简介"），Publisher 直接拿它导出。修复：①idea.yaml 选题输出新增 blurb 字段（120-250 字网文简介规范：场景化悬念钩子开篇/卖点具象化/中段直接引用规则·台词·数字片段/留白截断收尾/短句分段），保留 hook 字段兼容既有消费方；②Publisher 导出"## 简介"独立小节，优先 blurb（保留换行），旧数据（无 blurb）回退 hook→书名；③Book #9《规则怪谈：我在殡仪馆上夜班》补写 264 字简介（CC 撰写的方向性文案，可随时替换）并重新导出，零 LLM 调用。Book #9 其余章节时间坐标（0.18→0.263 递增）与 Ch2 Gate 第 2 次自愈为 V2.7 时间线预检/反馈闭环的真机生效证据，已记 PROJECT_STATUS。
- **文件**：prompts/idea.yaml、agents/publisher_agent.py、tests/test_publisher.py（新）、tests/test_prompt_contract.py（+2 断言）、PROJECT_STATUS.md、CHANGELOG.md；data/novel_agent.db（Book #9 idea JSON 补 blurb，运行时数据不入库）、novels/…（重新导出）。
- **风险**：低。blurb 由 LLM 生成存在编造细节风险（简介中的规则/台词未在正文出现），已注明可人工替换；旧数据兜底链完整（blurb→hook→title）。
- **测试**：191/191 全绿（+5：publisher 渲染 3 + idea 契约 2）。真机零 LLM 调用（重导出为纯渲染）。

## 2026-09-11 · V2.7（写作纪律三层加固：Prompt 契约 + 时间线代码化 + 检索基建，用户裁决"都做"）

- **阶段 1（策略 2，Prompt 契约重构）**：writer.yaml 新增铁律 13-17——视角纪律（单一视点/禁全知旁白）、情绪外化、信息留白（禁总结式收束句）、时间表述规范（单调向前/禁同章自相矛盾，直接对应 Ch7"二十分钟 vs 明天午夜"事故）、套话黑名单（9 条+同类变体）；附情绪外化正反对照风格基准。rewrite_system 同步纪律并修复既有编号重复。outline.yaml 新增铁律 14 契约边界：章卡只约定"发生什么"不约定"怎么写"。editor.yaml 新增四个文风诊断字段（immersion_score / narration_density / cliche_hits / pov_violations，只诊断不参与重写判定）与三项检查要点（视角/情绪外化/时间表述）；editor_agent.py 加 setdefault 结构兜底。
- **阶段 2（策略 1，时间线代码化）**：章卡新增结构化时间坐标 elapsed_days / duration_hours（存 chapter_card JSON，不触碰 story_bible 与 schema——铁律 #2 不破）。core/timeline.py 纯算术校验（零 token）：字段缺失/非数值/非正时长 → hard error；本章开始坐标早于上一章结束坐标 → "时间倒流" hard error，带具体数字与 fix_hint。接入 Card Gate 结构化预检（代码判定最终结论一部分，LLM 无权推翻）；OutlineAgent 注入上一章时间坐标文本。Card Gate 二连败升级路径：CardGateFailedError 新增 conflict_summary（两次尝试 hard_errors 按 check+description 去重合并的最小冲突集），main.py run 输出供人工决策（Ch10 式场景）。旧格式章卡（无坐标）兼容：仅跳过算术，不误伤。
- **阶段 3（策略 3，检索基建）**：core/retrieval.py 检索工具层（httpx + 进程内 TTL 缓存 + 指数退避重试；后端：ddg/bing/baidu/fanqie_author）——**不是 Agent、不进 AGENT_REGISTRY、未接入 pipeline**（生产接入维持冻结，等用户决策）。config.yaml 新增 retrieval 节；requirements.txt +httpx。v26r 探路收尾：httpx2 不可用改 httpx 并实跑（只读 HTTP、零 LLM token）——**DDG 可用且可解析（返回番茄/起点/QQ阅读链接）；Bing 可达；百度被安全验证拦截；番茄两个直连 API 返回空体（len=0）不可用**。证据 data/v26r_backend_probe_results_20260911.txt（data/ 不入库）。选题生成/验证分层：仅记录设计方向（见 PROJECT_STATUS），未实现 TopicGenerator（不过度工程化）。
- **文件**：prompts/writer.yaml、prompts/outline.yaml、prompts/editor.yaml、agents/editor_agent.py、agents/outline_agent.py、agents/card_gate.py、core/pipeline.py、core/timeline.py（新）、core/retrieval.py（新）、config.yaml、requirements.txt、main.py、tests/test_prompt_contract.py（新）、tests/test_timeline.py（新）、tests/test_retrieval.py（新）、tests/fixtures.py、tests/test_{card_gate,memory,narrative_progression,card_compliance}.py（第 2 章章卡补合法时间坐标 0.1 天）、PROJECT_STATUS.md、CHANGELOG.md、AI_CONTEXT.md。
- **风险**：低-中。①时间坐标由 LLM 填数，Outline 仍可能填错，但错误现在被零 token 预检确定性拦截（Ch10 式"两次拿到反馈仍错"将变成带数字的最小冲突集而非模糊重试）；②Editor 新增诊断字段依赖 LLM 输出，缺失时代码兜底为空值；③检索工具层未做反爬对策（百度/番茄直连失败已如实记录），DDG 为默认后端；④真机效果（Writer 视角纪律实际遵守率）未验证——需下次真机 run 观察 immersion/cliche_hits 数据。
- **测试**：186/186 全绿（基线 146 + 新增 40：prompt 契约 12 / 时间线 18 / 检索 10；6 个既有测试因第 2 章章卡需合法时间坐标而适配——非标准削弱：新校验生效的必然要求）。真机零 LLM 调用（探路为纯 HTTP 只读）。

## 2026-09-11 · V2.6 W3（Writer Reliability Probe，裁决 CONDITIONAL PASS）

- **内容**：Book #8 Ch7-10 连续纯 Level 0 生产探针（WB 执行生产管线，CC 逐章审计，生产代码冻结零修改）。结果：Ch7-9 全部 Level 0（零人工干预、干预率 0%），hidden-info 违规 0/3——W2 暴露的 Ch3 泄露/Ch6 过写同源风险**未复现**；Writer 约束违规 1 次（Ch9 初稿漏执行 main_event 三节拍，Compliance+Editor 双捕获、重写闭环自动修复，终版节拍齐全）；时间锚点 2 项漏网（Ch7 正文内部"距离午夜二十分钟"vs"明天午夜"矛盾、Ch9 超卡 span 2.5 小时，Editor/Consistency 均未捕获）。**Ch10 被 Card Gate 连续 2 次拦截（硬错误 4→2：时间锚点矛盾+内部矛盾），Outline agent 两次拿到精确修正反馈仍产出时间不一致的章卡，Writer 未被调用——生产链新瓶颈=Outline 层时间锚点推理随章节累积恶化**。质量：overall 79-85、pull 86-90，无崩塌。裁决：**Writer Reliability = CONDITIONAL PASS**（轻微违规+自动机制完整修复+零人工+无同源违规复现+质量稳定；未达 PASS 因 Ch7-10 未全部生产且时间纪律漏网）。20K 商业试验由项目负责人裁决；Ch10 重试需人工决策。
- **文件**：零生产改动。data/w3_production_runner.py、data/w3_ch{7,8,9}.json（均不入库）；PROJECT_STATUS.md（报告记录）。
- **风险**：中。时间锚点纪律在两个层面（Writer 表述/Outline 章卡）存在未被下游捕获的漂移，是 20K 试验的首要观察项。
- **测试**：未跑 unittest（零代码改动）。真机约 49 次 API 调用、3 次网络重试。W1（Ch1-3）=正向通过；W2（Ch1-6）=CONDITIONAL PASS；W3=CONDITIONAL PASS。

## 2026-09-11 · V2.6 Phase A+（Independent Replication Experiment，决策 PASS）

- **内容**：跨样本复现"真实市场研究+MarketAgent"的决策增量。新增两个 CC 编写样本：西幻《灰烬男爵》（近名戏剧）+ 修仙《青匣剑歌》（书名干净、无戏剧性，由《长生剑匣》改名而来）。生产代码冻结；A/B 强制盲评（双样本独立 SHA256 封存映射，事前承诺 6/10）。结果：3/3 样本 B>A——情绪典当行 52→78（+26）、西幻 45→79（+34）、修仙 54→79（+25）；用户两次盲选均命中研究组。**关键证明：无戏剧性样本增量依然成立**（增益来自数据密度与可追溯性，非命名冲突）。稳定提升维度=竞争识别/同质化/编辑决策/投稿价值；稿件内部诊断维度增量小（模型已有能力）。A 组系统性缺陷三样本复现（无来源联想式竞品+标注矛盾）。研究包利用率 82-100%。WB 研究通道双超时事故（~513K tokens 无送达）→ CC 直研替代，研究内容未受污染。
- **文件**：零生产改动。data/v26ap_*（样本/研究包/harness/报告/盲化文件，不入库）；PROJECT_STATUS.md（报告记录）。路径偏差（harness 非 run()）经执行审计后用户裁决继续，标记保留。
- **风险**：低。实验全程未触碰 agents/、core/、prompts/、tests/、schema、pipeline。
- **测试**：未跑 unittest（零代码改动）。真机 4 次 API 调用、0 重试。决策 PASS（多数样本 B>A、增量在关键决策维度、不依赖单一戏剧性发现、关键证据被正确利用）。下一步=Automated Research Reproduction POC（未自行启动）。
- **修正（2026-09-11 晚）**：PASS 降级为 CONDITIONAL（待无偏样本复核）——修仙样本"青匣剑歌"系检索后反向筛选的干净书名，方法学污染；正以原名《长生剑匣》重跑无偏复核。详见 PROJECT_STATUS.md。
- **无偏复核结果（2026-09-11 晚）**：原名《长生剑匣》同稿件/同 harness 重跑，盲评 A=51/B=84，**delta=+33**（灰烬男爵 +34 区间，显著偏离青匣剑歌 +25）→ 对照组筛选污染成立，**维持 CONDITIONAL，不恢复 PASS**。核心缺口：全部有效样本均带戏剧性发现，"研究包平淡无奇时研究是否仍有价值"从未验证——Phase B 前需补真正未经筛选的随机干净样本。另：起点《长生剑匣之剑道》单一快照级证据未获二次证实，研究组标注瑕疵已记录；WB 超时事故（~513K tokens）经归因确认不触及任何已盲评报告。

## 2026-09-11 · V2.6 Phase A（Market Evaluation Capability Experiment，决策 PASS）

- **内容**：验证真实市场研究材料对现有 MarketAgent 判断价值的增量。生产代码 FROZEN（零改动）；A Control / B Treatment 输入严格对齐（同一 Ch1-5 简报 + DB 输入，唯一差异=21 条纯事实 Research Package 注入）；CC 手工研究（番茄官方书籍页直读、官方征稿公告、三平台竞品存在性、2026 都市脑洞趋势数据），Purity Check PASS。人工盲评（映射 SHA256 封存，事前承诺 6/10）：A=52/100，B=78/100，10/10 维度 B ≥ A，用户选 B。关键增量：B 发现番茄平台存在同名已完结《情绪典当行》（维一7）+ 起点/QQ阅读近名作品 + 母题 5 版本——纯模型知识无法产生的决策级事实；来源三级核实通过（QQ阅读页面级核实、知乎条目独立二次搜索证实），B 未编造 package 外事实。归因纪律：只证明"研究包+MarketAgent"有价值，不证明检索实现方式。
- **文件**：零生产改动。data/v26a_research_package.json、data/v26a_phase_a_experiment.py、data/v26a_report_A.json / v26a_report_B.json、data/v26a_blind_map.json、data/v26a_blind_X.md / v26a_blind_Y.md（均不入库）；PROJECT_STATUS.md（报告记录）。
- **风险**：低。实验全程未触碰 agents/、core/、prompts/、tests/、schema、pipeline。
- **测试**：未跑 unittest（零代码改动）。真机 3 次 API 调用（1 次 JSON 截断重试）。决策 PASS（8 项条件全过）；Primary Bottleneck=检索供给链；未自动进入 Phase B。

## 2026-09-11 · V2.6 MarketAgent Capability POC（只读实验，决策 FAIL）

- **内容**：验证现有 MarketAgent 能否完成真正有价值的网文市场研究（基准《情绪典当行》）。实验 1 原样运行 MarketAgent.run(8)：输出泛化题材话术，零来源/零平台事实/零稿件映射；实验 2 无网路上限探针（同生产 LLM 路径 + 证据分级纪律）：7/7 问题全 C 级、零虚构来源——模型诚实承认无检索工具无法查证。结论：瓶颈=检索层缺失，非模型能力；0/7 研究能力、零证据链 → **决策 FAIL**。已给出最小增强提案（core/retrieval.py 检索工具层 + market.yaml 证据分级 + 输入读稿件正文 + 输出加 source/P0-P2），仅提案未实施。验证 oracle（CC WebSearch）独立核查：番茄平台上未发现《情绪典当行》（仅记"本次搜索范围未发现"）；都市脑洞为 2026 番茄男频断层第一题材（第三方 B 级来源）；情绪典当同题材作品存在但无番茄平台确认。
- **文件**：PROJECT_STATUS.md（报告 14 节）、data/v26_poc_*（实验脚本与结果，不入库）；零生产代码改动、不新增 Agent。
- **风险**：无。只读实验，未触碰 agents/、core/、prompts/、tests/、schema、pipeline。
- **测试**：未跑 unittest（无代码改动）。真机 2 次 API 调用、0 重试。决策 FAIL 依据：0/7 研究能力 + 零证据链 + 不满足"对通用基线的证据严谨性优势"。

## 2026-09-11 · V2.5 Phase 1-B（Consistency type-2 执行要求边界修复，验收 PASS）

- **内容**：收紧 Consistency Confirmation type-2 边界——Chapter Card execution omission（main_event / opening_hook / payoff / core_conflict / next_chapter_question 未执行/未落地/执行遗漏）不再作为 HARD 的独立依据，一律 downgrade_warning（属 Card Compliance 领域）；Card structural/factual constraint（information_hidden 泄露、时间锚点矛盾、能力边界违反、身份/因果链矛盾、Canonical Fact 矛盾）继续保留为 HARD 依据，即使证据来自 Chapter Card。职责迁移验证：NEG-Q2/NEG-F2 由 Card Compliance 捕获（missing_required_beat ×4/×3，passed=False），无双漏。TA-01（Time Anchor over-downgrade）= known weakness 未修；CS-01 = TEST_CONSTRUCTION_PROBLEM，out of scope。
- **文件**：prompts/consistency.yaml（仅此一个入库文件，三处措辞，零代码改动）；data/recall_validation_20260911.py（实验 harness：+2 干净 causal/state 样本、--runs 参数）、data/phase1b_compliance_check.py（新建实验脚本）——data/ 不入库
- **风险**：低。纯 prompt 措辞，不改 Raw Detector / 确认层组装 / fail-closed / schema / 状态机 / Writer / Editor / Card Gate。
- **测试**：146/146 全绿。真机验证 100 次调用、0 重试：NEG-Q2/NEG-F2 Consistency HARD = 0/3、0/3（FP 消失）；六类真实冲突回归全部 6/6 HARD（Canonical Fact / Time Anchor / Ability / Identity / Hidden Info / Causal-State，Causal-State 用 2 个新干净样本）；12 个 Phase 1 负样本 ×1 新增 FP = 0/12。Decision = PASS；未进入 Phase 2，未启动 5-chapter ×3 与 30-chapter validation。

## 2026-09-11 · V2.4 B0（Consistency 硬冲突二次确认）

- **内容**：ConsistencyAgent 新增二次确认层（复用本 Agent，不新增 Agent、不改 schema、不改 Pipeline 编排/状态机/need_rewrite/阈值/Editor/Card Gate/Writer）。初检保持敏感（temperature 0.7）产出 hard_conflict_candidates；有候选时以 confirmation 模板二次复核（temperature 0.2，config.yaml consistency.confirmation）：逐条判定 confirmed_hard / downgrade_warning，仅五类 Canonical 依据可直接证明 HARD（Canonical Fact 矛盾/章卡明确约束违反/时间锚点矛盾/能力边界违反/身份因果事实矛盾）；质量判断（伏笔太弱/张力不足/表现偏强可解释/推测作者意图等 8 类）强制降级 warning。代码兜底：fail-closed（确认输出不可用/漏判 → 候选维持 HARD）、confirmed_hard 必须带非空 canonical_reference 否则降级、候选之外的确认条目一律忽略（禁止发明新 HARD）、无候选不触发第二次调用。final hard_conflicts 只含确认条目，passed 只看 final hard_conflicts；reviews/issues JSON 存候选/确认/降级全链路。
- **文件**：prompts/consistency.yaml（confirmation_system/confirmation_user）、agents/consistency_agent.py、config.yaml、tests/fixtures.py（CONFIRMATION_CONFIRM/DOWNGRADE）、tests/test_consistency_confirmation.py（新增 15 项）、tests/test_consistency.py（冲突用例改 KeywordLLM 走确认）、tests/test_pipeline.py / tests/test_memory.py（LLM 序列适配确认调用）
- **风险**：中。Consistency 每次有候选多 1 次 LLM 调用（成本 +~1 倍）；确认层误降级真实冲突的理论风险靠 fail-closed + 依据要求 + 单元测试缓解，仍需真冲突章节召回验证。
- **测试**：146/146 全绿（131 既有 + 15 新增）。**Ch6 同输入 ×3 真机实验（不改正文）：raw candidates 0/2/1 仍漂移，confirmed HARD 0/0/0，final PASS 3/3**；此前三类漂移（便签伏笔/签字被迫/能力越界）全部被确认层以 Canonical 依据标准降级为 warning。5 次调用 0 重试。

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
