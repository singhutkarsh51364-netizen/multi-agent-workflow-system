"""Turn a run into a Markdown file you can keep or share."""

import re

from agentflow.costs import describe
from agentflow.database import Event, Run

LABELS = {
    "plan": "The plan",
    "tool": "{agent} used a tool",
    "review": "Supervisor",
    "handoff": "The team asked",
    "human": "You",
}


def build_report(run: Run, events: list[Event], people: dict[str, str] | None = None) -> str:
    """The goal and answer, then how the team got there. Drafts are left out to keep it short."""
    started = run.created_at.strftime("%d %B %Y, %H:%M UTC")
    parts = [f"# {_one_line(run.goal)}", f"Started {started}. Status: {run.status}."]
    if run.answer:
        parts.append(f"## Answer\n\n{run.answer}")

    steps = [_step(event, people or {}) for event in events if event.kind in LABELS]
    if steps:
        parts.append("## How the team got there\n\n" + "\n".join(steps))
    if usage := describe(run):
        parts.append(f"## AI use\n\n{usage}")
    return "\n\n".join(parts) + "\n"


def report_name(run: Run) -> str:
    """A file name every system accepts, such as plan-a-trip-to-goa.md."""
    words = re.sub(r"[^a-z0-9]+", "-", run.goal.lower())[:50].strip("-")
    return f"{words or 'report'}.md"


def _step(event: Event, people: dict[str, str]) -> str:
    label = people.get(event.user_id) or LABELS[event.kind].format(agent=event.agent.capitalize())
    first, *rest = event.message.splitlines() or [""]
    if event.kind == "plan":
        first, rest = "", [first, *rest]
    # Indented lines stay part of the same list item.
    lines = [f"- **{label}:** {first}".rstrip(), *(f"  {line}".rstrip() for line in rest)]
    return "\n".join(lines)


def _one_line(text: str) -> str:
    return " ".join(text.split())
