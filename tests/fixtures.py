"""测试共用夹具。"""

BIBLE = {
    "premise": "普通人觉醒异能，在都市中崛起。",
    "world": "现代都市，存在隐藏的异能者世界。",
    "characters": [
        {"name": "张三", "role": "主角", "description": "普通上班族，性格坚韧，觉醒雷电异能。"}
    ],
    "factions": [{"name": "管理局", "description": "监管异能者的官方组织。"}],
    "locations": [{"name": "滨海市", "description": "故事主舞台，沿海大都市。"}],
    "timeline": [{"event": "张三觉醒异能", "order": 1}],
    "power_system": "异能分 F 到 S 级，觉醒需契机，使用消耗精神力。",
    "glossary": [{"term": "觉醒", "definition": "普通人获得异能的过程。"}],
    "unresolved_threads": [{"name": "张三的身世", "description": "张三父母失踪之谜，后期回收。"}],
    "forbidden_facts": ["主角的雷电对管理局局长无效。"],
    # 事实锁定表（V2.11）：三段必需，后续剧情必须遵守
    "protagonist_facts": {
        "age": "26", "identity": "快递员，独居",
        "ability": "雷电异能，F 级，觉醒于第一章",
        "personality": "遇事先权衡再行动，护短",
        "current_goal": "弄清自己能力的来源",
        "long_term_goal": "查清父母失踪真相",
        "known": ["异能者世界存在"],
        "unknown": ["父母的下落", "自己能力的上限"],
        "resources": ["过硬的身体素质"],
        "costs": ["使用能力后精神力透支"],
    },
    "world_facts": {
        "confirmed_rules": ["异能者受管理局登记管理"],
        "unconfirmed_rules": ["传闻：雷电系有隐藏的觉醒血统（主角推测）"],
        "known_factions": ["管理局（官方监管）"],
        "known_limits": ["F 级异能者无法对抗 B 级以上"],
        "ability_boundaries": ["雷电异能每天全力释放不超过 3 次"],
        "forbidden": ["F 级不能瞬移"],
    },
    "relationship_facts": [
        {"members": "张三与妹妹张小满", "knows": "互相知道对方的存在与生活状况",
         "knowledge_gap": "妹妹不知道张三已觉醒",
         "conflict": "无", "attitude_toward_protagonist": "关心但察觉异常"},
    ],
}

CARD = {
    "chapter_no": 1,
    "title": "觉醒",
    "reader_goal": "体验主角第一次使用能力的爽感",
    "opening_hook": "深夜订单送达的地址根本不存在",
    "protagonist_goal": "弄清诡异订单的真相并安全脱身",
    "protagonist_emotion": "恐惧中带着压抑的愤怒",
    "opponent_goal": "把主角拖入异常事件",
    "core_conflict": "主角被异常事件缠住，必须在失控前控制住新能力",
    "main_event": "张三首次用愤怒情绪具现武器击退异常，并发现妹妹似乎知道异常事件",
    "information_revealed": ["情绪可以具现为武器"],
    "information_hidden": ["妹妹的秘密", "管理局的来历"],
    "power_system_change": "首次具现：愤怒情绪 → 武器",
    "emotional_curve": "紧张→恐惧→爆发→释放→疑惑",
    "payoff": "第一次使用能力的爽感",
    "foreshadowing_added": ["妹妹似乎知道异常事件"],
    "foreshadowing_paid": [],
    "next_chapter_question": "妹妹为什么知道裂缝的存在？",
    "max_words": 3500,
    "characters": ["张三"],
    "locations": ["滨海市"],
    "time_anchor": "当天深夜",
    "previous_chapter_time": "第一章同日夜晚",
    "chapter_time_span": "约两小时",
    "elapsed_days": 0,
    "duration_hours": 2,
}

# Card Compliance LLM 预设（V2.4 Phase A）：代码按三档/越权/节拍组装 card_compliance
COMPLIANCE_OK = {
    "hidden_info_assessment": [],
    "unauthorized_expansions": [],
    "missing_required_beats": [],
}

COMPLIANCE_FAIL = {
    "hidden_info_assessment": [
        {"item": "妹妹的秘密", "status": "leaked",
         "reason": "旁白用确定结论句说出隐藏事实"},
    ],
    "unauthorized_expansions": [],
    "missing_required_beats": [],
}

# Card Gate 质检结果预设（V2.3）：代码以 hard_errors 为最终判定依据
GATE_PASS = {
    "passed": True,
    "hard_errors": [],
    "warnings": [],
    "suggestions": [],
    "retry_required": False,
    "feedback_for_outline": [],
    "repetition_risk": "low",
    "engine_note": "",
}

GATE_FAIL = {
    "passed": False,
    "hard_errors": [{
        "check": "power_authorization",
        "description": "章卡设计了未经授权的感知扩展",
        "evidence": "main_event: 新的感知维度",
        "fix_hint": "删除扩展描述，或在 power_system_change 中完整授权",
    }],
    "warnings": [],
    "suggestions": [],
    "retry_required": True,
    "feedback_for_outline": ["删除未经授权的感知扩展"],
    "repetition_risk": "low",
    "engine_note": "",
}

# 硬冲突二次确认预设（V2.4 B0）：judgments 按 candidate_index 一一对应初检候选
CONFIRMATION_CONFIRM = {
    "judgments": [{
        "candidate_index": 1,
        "confirmation": "confirmed_hard",
        "canonical_reference": "Bible 人物设定：张三性格坚韧",
        "evidence_in_chapter": "正文：张三跪地大哭放弃行动",
        "reason": "正文行为与已登记性格直接矛盾",
    }],
    "confirmation_summary": "确认 1 条硬冲突",
}

CONFIRMATION_DOWNGRADE = {
    "judgments": [{
        "candidate_index": 1,
        "confirmation": "downgrade_warning",
        "canonical_reference": "无",
        "evidence_in_chapter": "正文：伏笔仅一笔带过",
        "reason": "伏笔偏弱属质量判断，无 Canonical 依据证明事实矛盾",
    }],
    "confirmation_summary": "降级 1 条为警告",
}
