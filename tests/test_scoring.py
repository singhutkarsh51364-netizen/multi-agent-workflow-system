import json

import pytest

from agentflow import memory, scoring, store
from agentflow.database import Event, Run, open_session
from agentflow.errors import UserError


def examples(tmp_path, *goals):
    (tmp_path / "policy.md").write_text("The remote work budget is 25,000 rupees.")
    path = tmp_path / "goals.json"
    path.write_text(json.dumps(goals))
    return path


def problems(path):
    found = scoring.score(scoring.read_examples(path), path.parent)
    return [result.problem for result in found]


def test_good_and_bad_answers_are_told_apart(tmp_path):
    budget = {"goal": "What is the remote work budget?", "documents": ["policy.md"]}
    unknown = {"goal": "Explain quantum chips"}
    path = examples(
        tmp_path,
        {**budget, "expect": ["25000", ["nothing", "RUPEES"]]},
        {**budget, "expect": ["5,000"]},
        {**budget, "should_ask": True},
        {**unknown, "should_ask": True},
        {**unknown, "expect": ["qubit"]},
    )
    right, wrong, guessed, asked, stuck = problems(path)
    assert right == asked == ""
    assert wrong.startswith('The answer doesn\'t mention ["5,000"]')
    assert guessed.startswith("It should have asked")
    assert stuck.startswith("It asked:")


def test_nothing_is_left_behind(tmp_path):
    goal = {"goal": "What is the remote work budget?", "documents": ["policy.md"], "expect": ["x"]}
    problems(examples(tmp_path, goal))
    assert memory.list_documents() == []
    assert memory.recall(goal["goal"]) == []
    with open_session() as session:
        assert session.query(Run).count() == session.query(Event).count() == 0
    with store.open_checkpointer() as checkpointer:
        assert list(checkpointer.list(None)) == []


@pytest.mark.parametrize("content", ["not json", '[{"expect": ["x"]}]', '[{"goal": "Hi"}]'])
def test_a_broken_list_says_so(tmp_path, content):
    path = tmp_path / "goals.json"
    path.write_text(content)
    with pytest.raises(UserError):
        scoring.read_examples(path)
