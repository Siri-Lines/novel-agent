# 变更记录

格式：日期 / 版本 / 修改内容 / 涉及文件 / 风险 / 测试结果。

## 2026-09-12 · V2.10（超限拆章规则 + Book #9 对齐 9 小章 + Ch10 真机续写成功，测试 264→280）

- **背景**：①用户裁决"先把超出字数拆章规则嵌入，但要保有连贯性，全书由 6 章变 9 小章，重新对齐后继续写"；②V2.8 P2a 压缩 pass 对深层水字数一次不够（Ch5/Ch6 压缩后仍 OVER_TARGET），需要"压缩优先、拆章兜底"的两级篇幅治理；③V2.9 心理在场契约补充第四类"决策判断与动机"（用户要求读者能回答"他为什么这么做、此刻在想什么"），测试 264→266。
- **拆章机制（提示词层）**：writer.yaml 新增 split_system/split_user——核心纪律"只拆不改"（保留全部节拍/人物/伏笔/心理活动含决策判断与动机），允许修改仅限 a) 拆分点 ≤150 字桥接钩子、b) 过渡微调、c) 删冗余渲染；拆分点选自然断点（场景转换/行动暂歇/悬念落地前），禁在动作/对白/心理活动中间下刀；上半章收在悬念/未完成动作，下半章不写前情回顾直接续；心理与氛围两侧分布（禁"一侧只有动作没有内心"）；输出 partA + `---SPLIT---` 单行标记 + partB，别无他物。
- **拆章机制（编排层）**：agents/writer_agent.py 新增 split()（读 Bible/Card 调 LLM，返回带标记文本，不写库）；core/pipeline.py——edit_chapter 在 MAX_REWRITES 循环后新增拆章触发（_split_plan：writing.split_on_over=true 且 word_count > max_words×hard_over_ratio，即压缩/重写后终版仍超硬上限 4025 字才触发）；_split_parts 校验（恰好一个标记行、两侧非空、各 ≤ 硬上限、小侧 ≥ 大侧 50%）；_run_split_pass（writer.split → 校验 → Editor 以合并文本重审 split_1 版本 → 变差回退 → _apply_split）；_apply_split（后半章新插入 chapter_no+1 行，后续章节号逐一上移——降序更新避开 UNIQUE 冲突，新行复制 chapter_card/status/volume_no）。produce_next_chapter 拆章支持：上下两部分分别过一致性（check_consistency_multi 逐部分检查、阶段只推进一次、passed=全部通过、score=min、硬冲突合并）与记忆/新鲜度（父章先行保证记忆链顺序）。main.py cmd_run 改 while 循环按 DB MAX(chapter_no) 推进（拆章后章号位移安全）；cmd_demo 打印拆章信息。
- **config**：config.yaml writing.split_on_over: true（开关，默认开）。
- **Book #9 对齐（数据层，零 LLM）**：data/align9_20260912.py——先备份 data/novel_agent.db.bak_20260912_align9；解析导出稿 `# ` 标题（首个 h1 为书名，章索引从 [4] 起）；id36 6→8、id35 5→6 降序重编号；id34/35/36 更新为（上）内容与标题；插入 id37/38/39 三个（下）新行。结果 9 小章章号连续：夜班第一具尸 4611 / 头七倒计时 4479 / 苏小晚的夜班日志 3925 / 更衣室的门（上）3288+（下）2445 / 空号回音（上）3553+（下）2486 / 档案室四十四分（上）3236+（下）2339。
- **对齐后遗症与修复**：首次 Ch10 run 在 Card Gate 二连败（7 个硬错误：时间矛盾/连续性/钥匙数矛盾/机制越权等），Writer 未调用（符合设计）。根因=三个（上）章保留拆分前整章记忆且章号标签错位（id35 标"第5章"实为 ch6、id36 标"第6章"×2 实为 ch8，标签序列 1,2,3,4,5,6,5,7,6,9 重复乱序），误导 Outline。修复：data/fix_memory_align9_20260912.py——删除 id34/35/36 陈旧 memory/novelty 评审 8 行、删除 Ch10 失败残留（id40《刻痕》）、backfill_chapter_memory(9) 以（上）正文重建记忆（真实 LLM，重建 [4,6,8]）→ 9 章记忆标签连续。阶段恢复：data/recover_stage_align9_20260912.py——上次 Gate 失败把阶段留在 OUTLINED，set_stage(EDITING) 后对末章两部分（id36/id39）跑 check_consistency_multi（通过，78 分 0 硬冲突）→ 阶段至 CONSISTENCY_CHECK。
- **Ch10 真机续写成功（13 次 LLM 调用，0 网络重试）**：Card Gate 第 2 次尝试通过（修复前 7 硬错误 → 修复后仅 2 警告：时间衔接偏差约两小时=网文可容忍级；"老周作为核心信息源"模式复用倾向）；章卡《第四把钥匙》（池聿与老周对质第四把钥匙，老周承认持有但拒绝交出，揭示集齐后果——镜面之门永久开启；池聿决定暂不集齐）；写作 2910 字符重写 1 次；Editor 总分 78 / AI味 82 / 钩子 72 / 追读 80，2813 字 NORMAL（**未触发压缩/拆章**——首章低于 3500 目标）；Consistency 72 分 0 硬冲突通过；Novelty 78 / medium（6 条过度模式留痕：更衣室镜子连续五章、碎片拼图、林薇门口提示等，第 11 章将首次面对 P0 重复治理硬注入检验）。全书 10 章重新导出。**观察**：V2.10 拆章在真机未触发（本章未超限），拆章路径仍以 280 项单测覆盖为准；V2.9 心理在场效果待正文抽读确认。
- **文件**：prompts/writer.yaml（split_system/split_user + V2.9 补丁铁律 14d）、prompts/editor.yaml（psych_depth 扩展）、agents/writer_agent.py（split）、core/pipeline.py（_split_plan/_split_parts/_run_split_pass/_apply_split/check_consistency_multi）、main.py（while 循环+拆章输出）、config.yaml（split_on_over）、tests/test_prompt_contract.py（+3）、tests/test_length_control.py（+11：TestSplitPlan 8 + TestSplitPass 4，含回退语义修正）、data/align9_20260912.py、data/fix_memory_align9_20260912.py、data/recover_stage_align9_20260912.py（均不入库）、PROJECT_STATUS.md、CHANGELOG.md。
- **风险**：①拆章仅在真机"未触发"过——触发路径由 12 项单测覆盖（含无效标记/失衡/变差三种回退），真机首拆时需观察（上）（下）衔接质量；②记忆重建依赖 LLM 重述（上）内容，信息保真度未逐条核对；③对齐把手工修订内容直接写入 DB，第 1-3 章（4611/4479/3925 字）仍超硬上限属历史遗留未处理；④books 阶段推进依赖手工恢复脚本（Gate 失败残留 OUTLINED 的状态自愈机制未产品化）。
- **测试**：280/280 全绿（264 + V2.9 补丁 2 + V2.10 拆章 14；零真实 API 调用）。真机：记忆重建 4 次 + 阶段恢复 2 次 + Ch10 13 次调用。

## 2026-09-12 · V2.9（反"文字冰冷"：心理在场契约 + 文风治理新触发，测试 257→264）

- **背景与诊断**：Book #9 第 4-6 章真机产出被用户判定"文字冰冷、缺乏温度"。诊断结论=系统性缺陷，非个别章节失误，五个根因：①writer.yaml 铁律 14"情绪外化"是单向禁令（只禁直接命名情绪、正例全是外部动作），模型学到"只写动作最安全"，心理层被挤出；②铁律 7 把"心理独白"列入凑字数禁令 + 铁律 15 要求段落一律收在动作/对白上，双重压制内心戏；③Editor 的 immersion_score 定义只检测"外化 vs 旁白解释"，检测不到"心理缺席"——纯动作流水账的沉浸感反而不低（Ch4-6 沉浸感 74-80），且文风治理仅 narration_density=high 且 immersion<60 才触发，冰冷章节永远够不着触发条件；④P2a 压缩 pass 建议文本未保护心理节拍，超篇幅时最先被砍的恰是情绪层；⑤rewrite_system 无心理在场要求，重写/压缩过程中温度只减不增。
- **修改（提示词层）**：writer.yaml——铁律 3 补"克制不等于零度"；铁律 7 心理活动移出凑字数禁令并明确"删减优先砍环境渲染不砍心理节拍"；铁律 14 重写为"情绪外化 + 心理在场"双要求（外化纪律保留，新增每章 ≥3 处视点人物心理活动、覆盖即时反应/内心独白/内心冲突三类中至少两类，恐惧不允许只写动作，心理活动受 information_hidden 边界约束）；铁律 15 允许心理转折段收在念头落定处；新增铁律 18 恐怖氛围营造（具体感官+日常细节失灵+即时心理反应三件套，压抑顶点写"人在扛"不写"氛围渲染"）与铁律 19 题材基调连贯（冷峻语调不变，温度只落在内心密度，保证与前 3 章文风衔接）；风格基准从 2 组扩到 8 组（新增纯流程反例、动作+心理咬合、即时反应+自我对话、恐怖落地四组正反例，样例方向与 Book #9 Ch4-6 手工修订稿一致）。rewrite_system 铁律 9 同步"心理在场"，题材原则 10 禁止修改时删薄心理层。
- **修改（诊断与闭环层）**：editor.yaml——immersion_score 定义修正（"流程文"同样扣分，外化干净但无人扛不成立）；新增第五个文风诊断字段 psych_depth（low/medium/high，判定标准写明），检查要点新增"心理在场"与"恐怖氛围"两项；editor_agent.py setdefault("psych_depth", "") 兜底。core/pipeline.py——_style_plan 新增确定性触发：psych_depth=="low" → 定向文风 pass（未知值/缺失不触发，保守兼容旧评审）；_compress_plan 压缩建议显式保护心理活动与情绪节拍。诊断只留痕不参与 need_rewrite 的边界维持不变（V2.7 决策不回退）。
- **如何消除冰冷感（逐项对应根因）**：根因①②→ 铁律 14 双要求 + 铁律 7/15 豁免，让"写心理"从违规动作变成合规义务，模型不再因怕扣分而只写动作；根因③→ psych_depth 字段让"心理缺席"成为可被 Editor 说出的诊断 + style_1 触发信号，冰冷章节首次有反馈闭环（此前 Ch4-6 沉浸感 74-80 永不触发）；根因④→ 压缩保护条款防止篇幅治理逆向删除温度；根因⑤→ 重写契约同步，保证重写/压缩不流失心理层。恐怖氛围由铁律 18 从"形容词堆砌"转向"感官+心理承受过程"，压抑基调与悬疑题材正向绑定；铁律 19 保证温度增量不破坏前 3 章建立的冷峻语调（Book #9 Ch4-6 手工修订已验证该方向可行：克制外壳+在场的内心）。
- **文件**：prompts/writer.yaml、prompts/editor.yaml、agents/editor_agent.py、core/pipeline.py、tests/test_prompt_contract.py（+5）、tests/test_length_control.py（+3）、PROJECT_STATUS.md、CHANGELOG.md。schema/状态机/Card Gate/一致性零改动。
- **风险**：低-中。①心理在场量化下限（≥3 处）可能促使 LLM 机械凑数——Editor psych_depth 判定标准与"与剧情咬合"要求可反向拦截，真机观察；②psych_depth 为 LLM 输出字段，可能漏报（缺失=不触发，fail-open 方向安全）；③铁律 18 依赖题材判断，非恐怖题材章节可能产生轻度氛围过渲染——措辞已限定"悬疑/规则怪谈题材适用"；④真机效果未验证，需下次 run 观察 psych_depth 分布与 immersion_score 变化。
- **测试**：264/264 全绿（基线 257 + 新增 8：writer 契约 4 / editor 契约 2 / 文风治理触发 3 - 合并计入 8 项断言组；零真实 API 调用）。

## 2026-09-12 · V2.8（P0+P1+P2 五项改进一次交付，测试 191→257）

- **P0 Novelty→Outline 反馈闭环**：core/repetition.py（新，零 LLM 纯代码）——persistent_patterns() 扫 reviews agent='novelty' 的 overused_patterns，同一模式连续 ≥2 章被标记（规范化后任一方向包含，容忍 LLM 措辞差异）即命中；directives_text() 注入 Outline user 模板新增【重复治理指令】段（硬约束级：彻底规避、仅替换名词不算规避）；escalation_text() + pattern_in_card() 接入 Card Gate——连续命中模式在章卡文本中确定性复现时升级为 hard error（check=repetition_escalation，代码判定 LLM 无权推翻），有变奏则降为 warning+engine_note；card_gate.yaml 新增规则 7b 与【连续过度模式】注入段；hard_errors 合并顺序 structural+escalation+LLM。治理触发判定全部确定性，检测（Novelty）与治理（Outline/Gate）分离。
- **P1a 检索接入 MarketAgent + 选题两层分离**：①MarketAgent 重写——PipelineRunner 在 retrieval.enabled 时构建 RetrievalClient 注入（未启用保持 None 零网络请求）；gather_search_results() 以 topic+"网文"/"番茄小说" 两个后缀检索（单查询失败不影响其他，状态 disabled/no_results/error/partial/ok 五档降级），结果注入 user 模板【检索结果】段；market.yaml 重写为证据纪律版（S/A/B/C 来源分级 + FACT/OBSERVATION/INFERENCE/EDITORIAL_JUDGMENT 陈述分级；禁止编造书名/数字/榜单；检索不到写"本次搜索范围未发现"；输出 schema 新增 sources/competitors）。②选题两层分离——core/title_check.py（新，零 LLM）：normalize_title 规范化 + 最长公共子串 classify_match（双向包含=exact，≥2 字非通用词公共子串=near）+ check_title 产出 risk/exact_matches/near_matches/results，检索异常捕获降级 risk=unknown；PipelineRunner.verify_ideas() 对每个候选书名查重写回 books.idea（select_idea 整体保存故 title_check 天然持久化）；main.py 新增 verify-ideas 子命令（零 LLM，打印 high/medium/low/unknown 与撞名明细，人工核实后选定）。只供给证据不拦截——选题决策权在人。
- **P1b 正文内时间表述提取**：core/text_time.py（新，零 token）——extract_time_expressions() 中文数字解析（"二十三"=23、"半"=0.5、"一个半小时"=1.5）+ 时长正则（小时/分钟/天/周/月）+ 跳天标记（第X天/次日/X天后），先提取跳天并对覆盖区间掩码再提时长（防"第二天"误认 48h、"三天后"双计）；check_text_time() 与章卡 elapsed_days/duration_hours 算术比对（子区间时长>span 或 24×跳天数>span 即 finding），旧格式章卡兼容 skip。EditorAgent.run 接入：结果留痕 review['time_expression_check'] + findings 注入 problems（定点重写可见），但不单独触发 need_rewrite（网文标准：分钟级出入只 warning 精神）。
- **P2a 篇幅硬约束**：PipelineRunner.edit_chapter 新增定向压缩 pass——word_count 超 max_words×hard_over_ratio（默认 1.15，config writing 节；max_words 取 card.max_words 优先）即构造只含【篇幅硬约束】problems 的定向评审调 writer.rewrite（label compress_1）+ 重评审 + 变差回退。Book #9 三章 4342/4263/3719 vs 3500 型超卡会被纯算术捕获，不依赖 Editor 的 length_verdict；自然小幅超出（剧情完整优先）不触发。
- **P2b 文风治理闭环**：同机制定向文风 pass——cliche_hits ≥ style.max_cliche_hits（默认 3）或 narration_density=high 且 immersion_score < high_density_immersion_floor（默认 60，Editor 未输出 immersion 不构成触发信号）→ 定向重写（label style_1）+ 变差回退。V2.7 的"只诊断不动作"补上低成本闭环。
- **pass 机制统一约束**：两个定向 pass 均为确定性字段触发、各一次机会、变差即回退（采纳的版本写回库内，后续重写以它为基线）；不占 MAX_REWRITES=2 常规预算但计入 rewrite_count；edit_chapter 返回新增 targeted_passes 字段可观测。
- **文件**：core/repetition.py（新）、core/title_check.py（新）、core/text_time.py（新）、core/pipeline.py、agents/market_agent.py（重写）、agents/outline_agent.py、agents/card_gate.py、agents/editor_agent.py、prompts/{market,outline,card_gate}.yaml、main.py、config.yaml（retrieval.enabled / writing.hard_over_ratio / style 节）、tests/fakes.py（KeywordLLM 记录 last_prompt）、tests/test_repetition_loop.py（新 13）、tests/test_retrieval_integration.py（新 19）、tests/test_text_time.py（新 15）、tests/test_length_control.py（新 19）、PROJECT_STATUS.md、CHANGELOG.md、AI_CONTEXT.md。writer_agent.py / consistency / schema / 状态机零改动。
- **风险**：中。①P0 升级路径依赖 Novelty overused_patterns 的历史质量——模式措辞漂移可能漏报（_same_pattern 包含匹配已容忍，未命中=不治理，fail-open 方向安全）；②P1a DDG 检索无反爬对策，限流时降级 unknown/partial 不阻断流程；title_check 的 near 判定（≥2 字公共子串）对短书名可能偏保守，人工核实环节兜底；③P1b 中文时间表述提取覆盖常见模式，"一炷香/盏茶"等文学化表述未覆盖（不误报，只漏报）；④P2 压缩/文风 pass 每次触发增加 2 次 LLM 调用（rewrite+重评审），变差回退保证不会比初稿更差；⑤全部治理动作的真机效果未验证——需下次真机 run 观察 Book #9 Ch4+ 的重复模式复刻率、篇幅达标率、cliche_hits 数据。
- **测试**：257/257 全绿（基线 191 + 新增 66：重复闭环 13 / 检索集成 19 / 时间表述 15 / 篇幅文风 19；零真实 API 调用）。真机零 LLM 调用。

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
