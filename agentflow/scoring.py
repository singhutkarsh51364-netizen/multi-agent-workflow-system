"""Runs a list of example goals and checks each answer, to compare models or prompts."""

import json
import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from agentflow import documents, memory, service, store
from agentflow.costs import describe
from agentflow.errors import UserError


class Example(BaseModel):
    goal: str
    documents: list[str] = []  # files next to the list of goals
    # Texts the answer has to contain. In a list of texts, any one of them is enough.
    expect: list[str | list[str]] = []
    should_ask: bool = False  # the documents don't have the answer, so guessing is wrong


@dataclass
class Score:
    goal: str
    problem: str  # empty when the run did what it should
    seconds: float
    usage: str


def read_examples(path: Path) -> list[Example]:
    try:
        examples = TypeAdapter(list[Example]).validate_json(path.read_bytes())
    except OSError as error:
        raise UserError(f"Can't read {path}: {error.strerror}.") from error
    except ValidationError as error:
        first = error.errors()[0]
        place = " ".join(str(part) for part in first["loc"])
        raise UserError(f"{path.name} is not a list of goals. {place}: {first['msg']}") from error
    for example in examples:
        if not example.expect and not example.should_ask:
            raise UserError(f"Nothing to check for this goal: {example.goal}")
    return examples


def score(examples: list[Example], folder: Path) -> Iterator[Score]:
    """Every goal gets an empty workspace, so it can't use the memory of another one."""
    for example in examples:
        workspace_id = f"score-{uuid.uuid4().hex[:24]}"
        try:
            for name in example.documents:
                documents.add_file(Path(name).name, (folder / name).read_bytes(), workspace_id)
            started = time.monotonic()
            run_id = store.create_run(example.goal, workspace_id)
            service.execute_run(run_id)
            run = store.get_run(run_id)
            seconds = time.monotonic() - started
            yield Score(example.goal, _find_problem(example, run), seconds, describe(run))
        finally:
            store.delete_runs(workspace_id)
            memory.delete_workspace(workspace_id)


def _find_problem(example: Example, run: store.Run) -> str:
    if run.status == "failed":
        return f"It failed: {run.error}"
    if example.should_ask:
        return "" if run.status == "waiting" else f"It should have asked, but said: {run.answer}"
    if run.status == "waiting":
        return f"It asked: {run.question}"
    missing = [expected for expected in example.expect if not _contains(run.answer, expected)]
    if missing:
        return f"The answer doesn't mention {json.dumps(missing, ensure_ascii=False)}: {run.answer}"
    return ""


def _contains(answer: str, expected: str | list[str]) -> bool:
    choices = [expected] if isinstance(expected, str) else expected
    return any(
        # Whole words and numbers only, so that 500 isn't found in 4500.
        re.search(rf"(?<!\w){re.escape(_plain(choice))}(?!\w)", _plain(answer))
        for choice in choices
    )


def _plain(text: str) -> str:
    """Ignore capitals, and write 25,000 and 25000 the same way."""
    return re.sub(r"(?<=\d),(?=\d)", "", text.lower())
