"""A stand-in for a real model, so the project runs without an API key.

It follows fixed rules and understands nothing. It is here to show the whole workflow, including
the human handoff, and to give the tests predictable replies.
"""

import re
import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from agentflow.agents import Plan, Review, Step


class DemoModel(BaseChatModel):
    tool_names: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "demo"

    def bind_tools(self, tools: list, **kwargs: Any) -> "DemoModel":
        return DemoModel(
            tool_names=[getattr(item, "name", None) or item.__name__ for item in tools]
        )

    def with_structured_output(self, schema: type, **kwargs: Any) -> RunnableLambda:
        def reply(messages: list[BaseMessage]) -> dict:
            if schema is Plan:
                parsed = _plan(_section(messages, "Goal"))
            else:
                parsed = Review(verdict="accept", feedback="Matches what the step asked for.")
            return {"raw": AIMessage(""), "parsed": parsed}

        return RunnableLambda(reply)

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        name, arguments = self._next_call(messages)
        call = {"name": name, "args": arguments, "id": f"call_{uuid.uuid4().hex}"}
        message = AIMessage("", tool_calls=[call])
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _next_call(self, messages: list[BaseMessage]) -> tuple[str, dict]:
        goal = _section(messages, "Overall goal")
        notes = _section(messages, "What the human told us")
        earlier = _section(messages, "Results of earlier steps")
        last = messages[-1]

        if "search_wikipedia" in self.tool_names:
            if not isinstance(last, ToolMessage):
                return "search_documents", {"query": goal}
            if last.content != "No matching documents.":
                return _draft(f"From your documents:\n\n{last.content}")
            if notes:
                return _draft(f"From the human:\n\n{notes}")
            return _draft(
                "I found nothing about this in the documents.",
                confidence=0.2,
                question="Your documents don't cover this goal. What facts should I use?",
            )

        if "calculate" in self.tool_names:
            numbers = re.findall(r"\d+(?:\.\d+)?", earlier)
            return _draft(f"The findings hold {len(numbers)} figures. The main points are above.")

        return _draft(f"**{goal}**\n\n{earlier}\n\n_Demo mode: put together without an AI model._")


def _plan(goal: str) -> Plan:
    return Plan(
        steps=[
            Step(agent="researcher", task=f"Find facts for: {goal}", needs_earlier=False),
            Step(agent="analyst", task="Pick out what matters most", needs_earlier=True),
            Step(agent="writer", task="Write the final answer", needs_earlier=True),
        ],
        question="",
    )


def _draft(output: str, confidence: float = 0.9, question: str = "") -> tuple[str, dict]:
    return "Draft", {"output": output, "confidence": confidence, "question": question}


def _section(messages: list[BaseMessage], title: str) -> str:
    """Read one "## Title" part back out of the prompt."""
    match = re.search(rf"^## {title}\n(.*?)(?=\n\n## |\Z)", messages[1].text, re.S | re.M)
    return match.group(1) if match else ""
