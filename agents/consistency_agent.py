"""ConsistencyAgent：检查人物、时间线、设定、伏笔、能力边界一致性。

输出：hard_conflicts / warnings / suggestions（chat_json）。
passed 只由 hard_conflicts 决定（质量问题归 Editor/Rewrite 处理），
写入 reviews 表（agent='consistency'）。只读 Story Bible。

V2.4 B0 硬冲突二次确认：初检保持敏感，产出 hard_conflict_candidates；
有候选时以 confirmation 模板二次复核（复用本 Agent，不新增 Agent、不改 schema），
逐条判定 confirmed_hard / downgrade_warning；final hard_conflicts 只含确认条目，
passed 只看 final hard_conflicts；无候选不触发二次确认。
fail-closed：确认输出不可用/漏判时该候选维持 HARD，不因确认失败放行；
confirmed_hard 必须给出非空 canonical_reference（无依据=未证明=降级）；
候选之外的确认条目一律忽略（禁止发明新 HARD）。
"""
import json

from core.story_bible import load_story_bible

from .base import BaseAgent


class ConsistencyAgent(BaseAgent):
    name = "consistency"

    def _confirmation_config(self) -> dict:
        conf = (self.config or {}).get("consistency", {}).get("confirmation", {})
        return conf if isinstance(conf, dict) else {}

    def _assemble_final(self, raw_hard: list, confirmation: dict) -> tuple[list, list, str]:
        """按二次确认结果组装 final hard_conflicts 与降级警告。"""
        judgments = confirmation.get("judgments") if isinstance(confirmation, dict) else None
        if not isinstance(judgments, list):
            confirmed = [dict(c) for c in raw_hard]
            for c in confirmed:
                c["confirmation"] = "confirmed_hard"
                c["confirmation_reason"] = "二次确认输出不可用（缺少 judgments），fail-closed 维持 HARD"
            return confirmed, [], "二次确认输出不可用（缺少 judgments），全部候选按初检处理"

        by_index: dict[int, dict] = {}
        ignored_extra = 0
        for j in judgments:
            if not isinstance(j, dict):
                continue
            try:
                idx = int(j.get("candidate_index"))
            except (TypeError, ValueError):
                continue
            if 1 <= idx <= len(raw_hard):
                by_index.setdefault(idx, j)
            else:
                ignored_extra += 1

        confirmed, downgraded = [], []
        for i, cand in enumerate(raw_hard, start=1):
            j = by_index.get(i)
            entry = dict(cand)
            if j is None:
                entry["confirmation"] = "confirmed_hard"
                entry["confirmation_reason"] = "确认器未判定该候选，fail-closed 维持 HARD"
                confirmed.append(entry)
                continue
            verdict = j.get("confirmation")
            reference = str(j.get("canonical_reference") or "").strip()
            reason = str(j.get("reason") or "")
            evidence = str(j.get("evidence_in_chapter") or "")
            if verdict == "downgrade_warning":
                entry["downgraded_from_hard"] = True
                entry["confirmation_reason"] = reason
                entry["canonical_reference"] = reference
                entry["evidence_in_chapter"] = evidence
                downgraded.append(entry)
            elif verdict == "confirmed_hard" and reference and reference != "无":
                entry["confirmation"] = "confirmed_hard"
                entry["confirmation_reason"] = reason
                entry["canonical_reference"] = reference
                entry["evidence_in_chapter"] = evidence
                confirmed.append(entry)
            elif verdict == "confirmed_hard":
                entry["downgraded_from_hard"] = True
                entry["confirmation_reason"] = (
                    reason or "判定 confirmed_hard 但未给出可证明的 canonical_reference"
                )
                entry["canonical_reference"] = reference
                entry["evidence_in_chapter"] = evidence
                downgraded.append(entry)
            else:
                entry["confirmation"] = "confirmed_hard"
                entry["confirmation_reason"] = (
                    f"确认器给出未识别判定 {verdict!r}，fail-closed 维持 HARD"
                )
                confirmed.append(entry)

        summary = str(confirmation.get("confirmation_summary") or "")
        if ignored_extra:
            summary = f"{summary}（确认器输出 {ignored_extra} 条越界条目已忽略）"
        return confirmed, downgraded, summary

    def run(self, chapter_id: int) -> dict:
        chapter = self.get_chapter(chapter_id)
        if not chapter["content"]:
            raise ValueError(f"chapter {chapter_id} 还没有正文")
        book_id = chapter["book_id"]
        bible = load_story_bible(self.db, book_id)
        card = json.loads(chapter["chapter_card"])

        facts = [self.row_to_dict(r) for r in self.db.execute(
            "SELECT category, statement FROM facts WHERE book_id = ?", (book_id,)
        ).fetchall()]
        threads = [self.row_to_dict(r) for r in self.db.execute(
            "SELECT name, description, status FROM plot_threads WHERE book_id = ?", (book_id,)
        ).fetchall()]

        ctx = dict(
            bible=json.dumps(bible, ensure_ascii=False),
            memory=self.memory_context(book_id, chapter["chapter_no"]),
            facts=json.dumps(facts, ensure_ascii=False),
            threads=json.dumps(threads, ensure_ascii=False),
            card=json.dumps(card, ensure_ascii=False),
            content=chapter["content"],
        )

        result = self.llm.chat_json(self.messages(**ctx))
        candidates = result.get("hard_conflicts") or []
        result["hard_conflicts"] = candidates
        warnings = result.get("warnings") or []
        result["warnings"] = warnings
        result["suggestions"] = result.get("suggestions") or []

        if not candidates:
            result["passed"] = True
            result["hard_conflict_candidates"] = []
            result["confirmed_hard_conflicts"] = []
            result["downgraded_to_warnings"] = []
            result["confirmation_summary"] = "无硬冲突候选，未触发二次确认"
        else:
            conf_cfg = self._confirmation_config()
            confirmation = self.llm.chat_json(
                self.messages_from(
                    "confirmation_system", "confirmation_user",
                    candidates=json.dumps(candidates, ensure_ascii=False),
                    candidate_count=len(candidates),
                    **ctx,
                ),
                temperature=conf_cfg.get("temperature", 0.2),
                max_tokens=conf_cfg.get("max_tokens", 3000),
            )
            confirmed, downgraded, summary = self._assemble_final(candidates, confirmation)
            result["hard_conflicts"] = confirmed
            result["warnings"] = warnings + downgraded
            result["hard_conflict_candidates"] = candidates
            result["confirmed_hard_conflicts"] = confirmed
            result["downgraded_to_warnings"] = downgraded
            result["confirmation_summary"] = summary
            result["passed"] = not confirmed

        self.db.execute(
            "INSERT INTO reviews (book_id, chapter_id, agent, score, issues, summary) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (book_id, chapter_id, self.name, result.get("score"),
             json.dumps(result, ensure_ascii=False),
             f"一致性 {'通过' if result['passed'] else '未通过'}"
             f"（初检候选 {len(candidates)} 个，确认 {len(result['confirmed_hard_conflicts'])} 个，"
             f"降级 {len(result['downgraded_to_warnings'])} 个，score {result.get('score')}）"),
        )
        self.db.commit()
        return result
