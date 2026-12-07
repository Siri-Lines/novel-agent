"""MarketAgent：市场/题材分析（V2.8 P1a 接入检索调用位）。

输入：题材方向（books.idea.topic）
检索：可选——PipelineRunner 在 retrieval.enabled 时注入 RetrievalClient，
      为题材构造搜索查询并把结果注入 Prompt（外部事实唯一来源）。
输出：市场热度、读者画像、差异化建议 + sources / competitors 证据链，
      写入 books.market_analysis。

证据纪律在 prompts/market.yaml（S/A/B/C 分级 + FACT/OBSERVATION/INFERENCE/
EDITORIAL_JUDGMENT）；检索不可用/失败时降级运行（status 记入分析结果），
绝不因检索问题阻断选题流程。
"""
import json

from .base import BaseAgent

# 题材检索的查询后缀：平台维度 ×2，覆盖主流渠道
SEARCH_SUFFIXES = ("网文", "番茄小说")
MAX_SEARCH_LINES = 12  # 注入 Prompt 的最大结果条数（控制上下文成本）


class MarketAgent(BaseAgent):
    name = "market"
    # RetrievalClient 由 PipelineRunner 注入（None = 检索关闭，纯内省模式）
    retrieval = None

    def gather_search_results(self, topic: str) -> tuple[str, str, list[str]]:
        """执行题材检索，返回 (注入文本, 状态, 查询列表)。

        状态：disabled（未注入客户端）/ no_results / error / ok。
        单个查询失败不影响其他查询；全部失败 → error（降级文本）。
        """
        if self.retrieval is None:
            return ("（检索未启用——你没有任何外部事实来源，所有市场判断只能"
                    "标 C 级并注明'模型推断'，禁止伪装成有来源的事实）"), "disabled", []
        queries = [f"{topic} {suffix}" for suffix in SEARCH_SUFFIXES]
        lines: list[str] = []
        failures = 0
        for query in queries:
            try:
                for r in self.retrieval.search(query):
                    lines.append(f"- [搜索:{query}] {r.title} — {r.url}")
            except Exception:
                failures += 1
        if not lines:
            reason = "error" if failures else "no_results"
            return ("（检索" + ("失败" if failures else "无结果") +
                    "——你没有任何外部事实来源，所有市场判断只能标 C 级"
                    "并注明'模型推断'，禁止编造书名/数字/平台数据）"), reason, queries
        text = "\n".join(lines[:MAX_SEARCH_LINES])
        if len(lines) > MAX_SEARCH_LINES:
            text += f"\n（其余 {len(lines) - MAX_SEARCH_LINES} 条略）"
        status = "partial" if failures else "ok"
        return text, status, queries

    def run(self, book_id: int) -> dict:
        row = self.db.execute(
            "SELECT genre, idea FROM books WHERE id = ?", (book_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"book {book_id} 不存在")
        payload = json.loads(row["idea"] or "{}")
        topic = payload.get("topic") or row["genre"] or "网文"

        search_results, retrieval_status, queries = self.gather_search_results(topic)
        analysis = self.llm.chat_json(self.messages(
            topic=topic, genre=row["genre"] or "未定",
            search_results=search_results,
        ))
        # 证据链结构兜底（LLM 漏输出时保持 schema 稳定）
        analysis.setdefault("sources", [])
        analysis.setdefault("competitors", [])
        analysis["retrieval_status"] = retrieval_status
        if queries:
            analysis["retrieval_queries"] = queries
        self.db.execute(
            "UPDATE books SET market_analysis = ?, updated_at = datetime('now','localtime') WHERE id = ?",
            (json.dumps(analysis, ensure_ascii=False), book_id),
        )
        self.db.commit()
        return analysis
