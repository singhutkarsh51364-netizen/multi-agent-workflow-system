from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from agentflow import database, llm, memory, store
from agentflow.agents import Plan, Review, Step
from agentflow.config import get_settings


@pytest.fixture(autouse=True)
def fresh_data(tmp_path, monkeypatch):
    """Give every test its own empty database and memory, whatever is in the developer's .env."""
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CHROMA_URL", "")
    for name in ("TAVILY_API_KEY", "LLM_MODEL", "LLM_INPUT_PRICE", "LLM_OUTPUT_PRICE"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("EMBEDDINGS", "hash")
    monkeypatch.setenv("QUEUE", "inline")
    monkeypatch.setenv("WEB_SEARCH", "true")
    for cached in (get_settings, database.engine, memory._client):
        cached.cache_clear()
    store.init_db()
    yield
    database.engine().dispose()


class ScriptedModel:
    """Plays back prepared replies, and keeps the prompts it was given."""

    def __init__(self, plans=None, reviews=(), turns=()):
        one_step = Plan(
            steps=[Step(agent="writer", task="Write it", needs_earlier=True)], question=""
        )
        self.replies = {Plan: list(plans or [one_step]), Review: list(reviews)}
        self.turns = list(turns)
        self.prompts = []
        self.instructions = []

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema, **kwargs):
        def invoke(messages):
            self.instructions.append(messages[0].text)
            self.prompts.append(messages[-1].text)
            return {"raw": AIMessage(""), "parsed": self.replies[schema].pop(0)}

        return SimpleNamespace(invoke=invoke)

    def invoke(self, messages):
        self.instructions.append(messages[0].text)
        self.prompts.append(messages[-1].text)
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn


@pytest.fixture
def script(monkeypatch):
    def use(**replies) -> ScriptedModel:
        model = ScriptedModel(**replies)
        monkeypatch.setattr(llm, "get_model", lambda: model)
        return model

    return use


def draft(output="Some work", confidence=0.9, question="", sources=()):
    args = {"output": output, "confidence": confidence, "question": question}
    args["sources"] = list(sources)
    return AIMessage("", tool_calls=[{"name": "Draft", "args": args, "id": "1"}])


ACCEPT = Review(verdict="accept", feedback="")
REVISE = Review(verdict="revise", feedback="Add a source")
ESCALATE = Review(verdict="escalate", feedback="Which year do you mean?")
