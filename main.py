"""AI Novel Agent V1 命令行入口。

用法:
    python main.py init       初始化 SQLite 数据库
    python main.py agents     列出所有 Agent
    python main.py pipeline   查看 Pipeline 状态机
    python main.py status     检查环境与配置
    python main.py demo       运行单章生产链 Demo（消耗真实 API，需先配置 .env）
"""
import argparse
import json
import os
import sys
from pathlib import Path

if sys.stdout.encoding and "utf" not in sys.stdout.encoding.lower():
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parent


def _setup():
    """连接数据库并构造 LLM 客户端（demo 等真实流程共用）。"""
    from core.config import get_config, resolve_path
    from core.llm import LLMClient
    from database.db import get_connection

    config = get_config()
    db_path = resolve_path(config["database"]["path"])
    if not db_path.exists():
        sys.exit("[!!] 数据库尚未初始化，请先运行: python main.py init")
    return get_connection(db_path), LLMClient(config), config


def cmd_init(_args) -> None:
    from core.config import get_config, resolve_path
    from database.db import init_db

    db_path = resolve_path(get_config()["database"]["path"])
    init_db(db_path)
    print(f"[OK] 数据库已初始化: {db_path}")


def cmd_agents(_args) -> None:
    import inspect

    from agents import AGENT_REGISTRY

    print(f"共 {len(AGENT_REGISTRY)} 个 Agent:\n")
    for name, cls in AGENT_REGISTRY.items():
        doc = (cls.__doc__ or inspect.getmodule(cls).__doc__ or "").strip().splitlines()[0]
        print(f"  {name:<16} {doc}")


def cmd_pipeline(_args) -> None:
    from core.pipeline import FALLBACK, FORWARD, Pipeline

    print("Pipeline 状态机:\n")
    for i, stage in enumerate(Pipeline(db=None).stages, start=1):
        nxt = f"-> {FORWARD[stage].value}" if stage in FORWARD else "(终态)"
        fb = f"[失败回退: {FALLBACK[stage].value}]" if stage in FALLBACK else ""
        print(f"  {i:>2}. {stage.value:<18} {nxt:<16} {fb}")


def cmd_status(_args) -> None:
    print(f"Python: {sys.version.split()[0]}")

    try:
        import openai, yaml, dotenv  # noqa: F401
        print("[OK] 依赖已安装: openai / pyyaml / python-dotenv")
    except ImportError as e:
        print(f"[!!] 缺少依赖 {e.name}: 请先 pip install -r requirements.txt")

    from core.config import PROJECT_ROOT as ROOT, get_config, resolve_path

    env_file = ROOT / ".env"
    if env_file.exists():
        key = os.getenv("OPENAI_API_KEY") or ""
        mask = f"{key[:6]}****" if key else "未设置"
        print(f"[OK] .env 存在, OPENAI_API_KEY: {mask}")
        print(f"    OPENAI_BASE_URL: {os.getenv('OPENAI_BASE_URL') or '未设置'}")
        print(f"    LLM_MODEL: {os.getenv('LLM_MODEL') or '未设置'}")
    else:
        print("[!!] .env 不存在: 请复制 .env.example 为 .env 并填入 API Key")

    try:
        cfg = get_config()
        db_path = resolve_path(cfg["database"]["path"])
        state = "已初始化" if db_path.exists() else "尚未初始化（运行 python main.py init）"
        print(f"[OK] config.yaml 已加载, 数据库: {db_path} ({state})")
    except Exception as e:
        print(f"[!!] 配置加载失败: {e}")


def cmd_demo(args) -> None:
    from core.pipeline import PipelineRunner

    print(f"== AI Novel Agent Demo（题材：{args.topic}）==")
    try:
        db, llm, config = _setup()
        runner = PipelineRunner(db, llm, config)

        book_id = runner.create_book(title=f"《{args.topic}》Demo", genre=args.genre, topic=args.topic)
        print(f"[1/9] 创建 Book #{book_id}（阶段: IDEA）")

        market = runner.analyze_market(book_id)
        print(f"[2/9] MarketAgent 市场分析完成（热度 {market.get('heat')}/10）")

        runner.generate_ideas(book_id, count=1)
        idea = runner.select_idea(book_id, index=0)
        print(f"[3/9] 选题: 《{idea.get('title')}》— {idea.get('hook')}（阶段: SELECTED）")

        bible = runner.build_story_bible(book_id)
        print(f"[4/9] Story Bible 完成: {len(bible.get('characters', []))} 人物 / "
              f"{len(bible.get('locations', []))} 地点（阶段: WORLD_BUILT）")

        chapter_id, card = runner.generate_chapter_card(book_id, chapter_no=1)
        gate_row = db.execute(
            "SELECT issues, summary FROM reviews WHERE chapter_id = ? AND agent = 'card_gate' "
            "ORDER BY id DESC LIMIT 1", (chapter_id,)
        ).fetchone()
        if gate_row:
            gate = json.loads(gate_row["issues"])
            print(f"[5/9] Chapter 1 Card: 《{card.get('title')}》（阶段: OUTLINED）")
            print(f"     Card Gate: {'通过' if gate['passed'] else '未通过'}（第 {gate.get('attempt')} 次尝试，"
                  f"硬错误 {len(gate.get('hard_errors') or [])} 个，警告 {len(gate.get('warnings') or [])} 个）")
        else:
            print(f"[5/9] Chapter 1 Card: 《{card.get('title')}》（阶段: OUTLINED）")
        print(f"     核心事件: {card.get('main_event')}")
        print(f"     章末问题: {card.get('next_chapter_question')}")

        content = runner.write_chapter(chapter_id)
        print(f"[6/9] Chapter 1 写作完成: {len(content)} 字符（阶段: WRITING）")

        result = runner.edit_chapter(chapter_id)
        review = result["final_review"]
        verdict = review.get("length_verdict") or review.get("length_status")
        print(f"[7/9] Editor 审稿闭环: 最终版本 {result['final_version']}，"
              f"重写 {result['rewrite_count']} 次（阶段: EDITING）")
        if result.get("targeted_passes"):
            print(f"     定向治理: {'、'.join(result['targeted_passes'])}")
        if result.get("split_extra_chapter"):
            se = result["split_extra_chapter"]
            print(f"     拆章: 已拆为（上）（下），新增第 {se['chapter_no']} 章《{se['title']}》")
        if result["rewrite_count"]:
            scores = " → ".join(
                f"{label}({rev.get('overall_score')})" for label, rev in result["all_reviews"].items()
            )
            print(f"     版本评分: {scores}")
        print(f"     总分 {review.get('overall_score')}，AI味 {review.get('ai_flavor_score')}，"
              f"钩子 {review.get('hook_score')}，追读动力 {review.get('next_chapter_pull_score')}")
        print(f"     核心事件: {review.get('core_event')}")
        print(f"     篇幅: {review.get('word_count')} 字（{verdict}）")
        if review.get("information_overload"):
            print(f"     [!] 信息过载: {review.get('overloaded_elements')}")
        if review.get("abrupt_mystery_terms"):
            print(f"     [!] 突兀专有名词: {review.get('abrupt_mystery_terms')}（{review.get('abrupt_terms_severity')}）")

        part_ids = [chapter_id]
        if result.get("split_extra_chapter"):
            part_ids.append(result["split_extra_chapter"]["chapter_id"])
        result = runner.check_consistency_multi(book_id, part_ids)
        hard = result.get("hard_conflicts") or []
        print(f"[8/9] Consistency 检查: score {result.get('score')}，硬冲突 {len(hard)} 个 -> "
              f"{'通过' if result['passed'] else '未通过'}")

        if not result["passed"]:
            print("    硬冲突:")
            for e in hard:
                print(f"    - [{e.get('type')}] {e.get('description')}")
            print("    已回退到 EDITING，修复后可重新检查。Demo 结束（未导出）。")
            return

        runner.approve(book_id)
        out = runner.export_book(book_id)
        print(f"[9/9] 导出完成: {out}（阶段: EXPORTED）")
        print(f"\nDemo 全部流程跑通 ✔（共 {llm.call_count} 次 LLM 调用）")
    except Exception as e:
        print(f"\n[!!] Demo 失败: {e}")
        sys.exit(1)


def cmd_verify_ideas(args) -> None:
    """选题检索验证（V2.8 P1a 选题两层分离：生成 → 检索查重 → 人工选定）。零 LLM 调用。"""
    from core.pipeline import PipelineRunner

    try:
        db, llm, config = _setup()
        runner = PipelineRunner(db, llm, config)
        ideas = runner.verify_ideas(args.book)
        print(f"== Book #{args.book} 选题查重（检索后端: {config.get('retrieval', {}).get('backend', 'ddg')}）==\n")
        risk_label = {"high": "[高] 名称已被占用/高度碰撞", "medium": "[中] 近名碰撞",
                      "low": "[低] 本次搜索未发现碰撞", "unknown": "[?] 未能判定"}
        for i, idea in enumerate(ideas):
            check = idea.get("title_check") or {}
            risk = check.get("risk", "unknown")
            print(f"  [{i}] 《{idea.get('title')}》 — {risk_label.get(risk, risk)}")
            if check.get("error"):
                print(f"      错误: {check['error']}")
            for m in check.get("exact_matches") or []:
                print(f"      撞名: {m}")
            for m in check.get("near_matches") or []:
                print(f"      近名: {m.get('result_title')}（公共片段「{m.get('common')}」）")
            for r in (check.get("results") or [])[:5]:
                print(f"      来源: {r.get('title')} — {r.get('url')}")
        print("\n提示: low 不等于安全（单一后端、前 N 条结果）；选定执行 python main.py run 前"
              "请对 high/medium 候选人工点开来源核实。")
    except Exception as e:
        print(f"\n[!!] 选题查重失败: {e}")
        sys.exit(1)


def cmd_run(args) -> None:
    from core.pipeline import CardGateFailedError, OutlineConflictError, PipelineRunner

    print(f"== 连续生产: Book #{args.book} → 第 {args.to} 章 ==")
    try:
        db, llm, config = _setup()
        runner = PipelineRunner(db, llm, config)
        book_id = args.book

        row = db.execute(
            "SELECT title, status FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None:
            sys.exit(f"[!!] book {book_id} 不存在")
        max_no = db.execute(
            "SELECT MAX(chapter_no) AS m FROM chapters WHERE book_id = ?", (book_id,)
        ).fetchone()["m"] or 0
        next_no = max_no + 1
        if args.to < next_no:
            sys.exit(f"[!!] 目标章 {args.to} 不晚于已有章节 {max_no}")

        print(f"《{row['title']}》已有 {max_no} 章，将生产第 {next_no}~{args.to} 章")

        backfilled = runner.backfill_chapter_memory(book_id)
        if backfilled:
            print(f"[backfill] 为第 {backfilled} 章补生成 Chapter Memory 与 Novelty 检查")

        report = {"book_id": book_id, "title": row["title"], "chapters": []}
        gate_failures = []
        no = next_no
        while no <= args.to:
            # 拆章会让章号顺延（V2.10），故每轮循环后按 DB 实际最大章号推进
            print(f"\n--- 第 {no} 章 ---")
            try:
                r = runner.produce_next_chapter(book_id, no)
            except CardGateFailedError as e:
                print(f"  [!!] Card Gate 连续失败，第 {no} 章未进入 Writer：")
                gate_failures.append({"chapter_no": no, "attempts": e.attempts,
                                      "conflict_summary": e.conflict_summary})
                for g in e.attempts:
                    print(f"      第 {g.get('attempt')} 次质检：{len(g.get('hard_errors') or [])} 个硬错误")
                    for err in g.get("hard_errors") or []:
                        print(f"        - [{err.get('check')}] {err.get('description')}")
                if e.conflict_summary:
                    print("      最小冲突集（去重合并，供人工决策）：")
                    for err in e.conflict_summary:
                        print(f"        * [{err.get('check')}] {err.get('description')}")
                        if err.get("fix_hint"):
                            print(f"          修法: {err['fix_hint']}")
                break
            except OutlineConflictError as e:
                print(f"  [!!] Writer 上报章卡冲突（OUTLINE_CONFLICT），第 {no} 章停止：")
                print(f"      {e.reason}")
                print("      修复方向：大纲层（修改章卡/设定矛盾），不是正文；修复后重跑。")
                break
            gate = r["card_gate"]
            print(f"  Card Gate: {'通过' if gate['passed'] else '未通过'}（第 {r['card_gate_attempts']} 次尝试）"
                  f"；警告 {len(gate.get('warnings') or [])}，重复风险 {gate.get('repetition_risk')}")
            for w in gate.get("warnings") or []:
                print(f"      - [warning:{w.get('check')}] {w.get('description')}")
            review = r["edit"]["final_review"]
            verdict = review.get("length_verdict") or review.get("length_status")
            print(f"  Card: 《{r['card'].get('title')}》— {r['card'].get('main_event')}")
            print(f"  写作: {len(r['content'])} 字符；重写 {r['edit']['rewrite_count']} 次，"
                  f"最终版本 {r['edit']['final_version']}"
                  + (f"，定向治理 {'、'.join(r['edit'].get('targeted_passes') or [])}"
                     if r['edit'].get("targeted_passes") else ""))
            if r.get("split_extra_chapter"):
                se = r["split_extra_chapter"]
                print(f"  拆章: 已拆为（上）（下），新增第 {se['chapter_no']} 章《{se['title']}》"
                      f"（一致性/记忆/新鲜度按两部分分别检查）")
            print(f"  Editor: 总分 {review.get('overall_score')}，AI味 {review.get('ai_flavor_score')}，"
                  f"钩子 {review.get('hook_score')}，追读 {review.get('next_chapter_pull_score')}，"
                  f"{review.get('word_count')} 字（{verdict}）")
            hard = r["consistency"].get("hard_conflicts") or []
            print(f"  Consistency: score {r['consistency'].get('score')}，硬冲突 {len(hard)} 个 "
                  f"{'通过' if r['consistency']['passed'] else '未通过'}")
            engine = r["novelty"].get("chapter_engine") or {}
            print(f"  Novelty: {r['novelty'].get('novelty_score')}，重复风险 {r['novelty'].get('repetition_risk')}，"
                  f"发动机 {engine.get('engine_type')}（风险 {engine.get('risk')}），"
                  f"结构相似度 {r['novelty'].get('structural_similarity')}，"
                  f"过度模式: {r['novelty'].get('overused_patterns')}")
            if not r["consistency"]["passed"]:
                print("  [!!] 一致性未通过，停止生产。硬冲突:")
                for e in hard:
                    print(f"      - [{e.get('type')}] {e.get('description')}")
                break
            report["chapters"].append({
                "chapter_no": no, "chapter_id": r["chapter_id"], "title": r["card"].get("title"),
                "main_event": r["card"].get("main_event"),
                "word_count": review.get("word_count"),
                "length_verdict": review.get("length_verdict"),
                "overall": review.get("overall_score"),
                "ai_flavor": review.get("ai_flavor_score"),
                "hook": review.get("hook_score"),
                "pull": review.get("next_chapter_pull_score"),
                "agency": review.get("protagonist_agency_score"),
                "power_system": review.get("power_system_score"),
                "commercial": review.get("commercial_score"),
                "rewrite_count": r["edit"]["rewrite_count"],
                "final_version": r["edit"]["final_version"],
                "targeted_passes": r["edit"].get("targeted_passes", []),
                "consistency_score": r["consistency"].get("score"),
                "card_compliance": r["edit"]["compliance"]["card_compliance"],
                "novelty_score": r["novelty"].get("novelty_score"),
                "repeated_patterns": r["novelty"].get("repeated_patterns"),
                "card_gate": {"passed": gate["passed"], "attempts": r["card_gate_attempts"],
                              "warnings": gate.get("warnings"),
                              "feedback_for_outline": gate.get("feedback_for_outline"),
                              "repetition_risk": gate.get("repetition_risk"),
                              "engine_note": gate.get("engine_note")},
                "chapter_engine": r["novelty"].get("chapter_engine"),
                "structural_similarity": r["novelty"].get("structural_similarity"),
                "repetition_risk": r["novelty"].get("repetition_risk"),
                "overused_patterns": r["novelty"].get("overused_patterns"),
                "time_anchor": r["card"].get("time_anchor"),
                "previous_chapter_time": r["card"].get("previous_chapter_time"),
                "chapter_time_span": r["card"].get("chapter_time_span"),
                "elapsed_days": r["card"].get("elapsed_days"),
                "duration_hours": r["card"].get("duration_hours"),
                "power_system_change": r["card"].get("power_system_change"),
                "memory": r["memory"],
                "split_extra_chapter": r.get("split_extra_chapter"),
                "split_parts": r.get("split_parts"),
            })
            max_no = db.execute(
                "SELECT MAX(chapter_no) AS m FROM chapters WHERE book_id = ?", (book_id,)
            ).fetchone()["m"] or no
            no = max_no + 1

        max_no_now = db.execute(
            "SELECT MAX(chapter_no) AS m FROM chapters WHERE book_id = ?", (book_id,)
        ).fetchone()["m"] or 0
        finished = bool(report["chapters"]) and max_no_now >= args.to
        report["card_gate_failures"] = gate_failures
        report["llm_calls"] = llm.call_count
        report["llm_retries"] = llm.retry_count
        if finished:
            runner.approve(book_id)
            out = runner.export_book(book_id)
            report_path = out.parent / "run_report.json"
            report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"\n全部完成 → 导出: {out}")
            print(f"运行报告: {report_path}（共 {llm.call_count} 次 LLM 调用，网络重试 {llm.retry_count} 次）")
        else:
            print(f"\n生产未完成全部章节（存在失败），未导出。"
                  f"（共 {llm.call_count} 次 LLM 调用，网络重试 {llm.retry_count} 次）")
    except Exception as e:
        print(f"\n[!!] 运行失败: {e}")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python main.py", description="AI Novel Agent V1")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("init", help="初始化 SQLite 数据库")
    sub.add_parser("agents", help="列出所有 Agent")
    sub.add_parser("pipeline", help="查看 Pipeline 状态机")
    sub.add_parser("status", help="检查环境与配置")
    demo = sub.add_parser("demo", help="运行单章生产链 Demo（需要 .env 配置 API）")
    demo.add_argument("--topic", default="都市异能", help="题材方向")
    demo.add_argument("--genre", default="都市", help="小说类型")
    run_p = sub.add_parser("run", help="连续生产：为已有书籍生产后续章节（真实 API）")
    run_p.add_argument("--book", type=int, required=True, help="书籍 ID")
    run_p.add_argument("--to", type=int, required=True, help="生产到第几章（含）")
    vfy = sub.add_parser("verify-ideas", help="选题检索查重（零 LLM；生成选题后、人工选定前执行）")
    vfy.add_argument("--book", type=int, required=True, help="书籍 ID")

    args = parser.parse_args()
    commands = {"init": cmd_init, "agents": cmd_agents, "pipeline": cmd_pipeline,
                "status": cmd_status, "demo": cmd_demo, "run": cmd_run,
                "verify-ideas": cmd_verify_ideas}
    if args.command is None:
        parser.print_help()
    else:
        commands[args.command](args)


if __name__ == "__main__":
    main()
