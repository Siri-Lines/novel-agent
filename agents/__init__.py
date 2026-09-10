"""Agent 注册表。Pipeline 通过本表调度 Agent，Agent 之间不直接调用。"""
from .base import BaseAgent
from .card_gate import CardGateAgent
from .consistency_agent import ConsistencyAgent
from .editor_agent import EditorAgent
from .idea_agent import IdeaAgent
from .market_agent import MarketAgent
from .outline_agent import OutlineAgent
from .publisher_agent import PublisherAgent
from .story_agent import StoryAgent
from .writer_agent import WriterAgent

AGENT_REGISTRY = {
    cls.name: cls
    for cls in (
        MarketAgent,
        IdeaAgent,
        StoryAgent,
        OutlineAgent,
        CardGateAgent,
        WriterAgent,
        EditorAgent,
        ConsistencyAgent,
        PublisherAgent,
    )
}
