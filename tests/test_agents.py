from datetime import date

import pytest
from conftest import ACCEPT, draft
from langchain_core.messages import AIMessage

from agentflow import agents, service, store
from agentflow.agents import Draft, Plan, Step


def do_step(agent="analyst"):
    calls = []
    result, _ = agents.do_step(
        {"agent": agent, "task": "Work it out"},
        goal="Goal",
        earlier=[],
        memories=[],
        human_notes=[],
        previous_output="",
        feedback="",
        max_rounds=3,
        workspace_id="",
        log=lambda *event: calls.append(event),
    )
    return result, calls


def tool_call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "1"}])


def test_tool_result_goes_back_to_the_agent(script):
    model = script(turns=[tool_call("calculate", expression="6 * 7"), draft("42")])
    result, calls = do_step()
    assert result.output == "42"
    assert model.prompts[1] == "42"
    assert calls == [("tool", "analyst", "calculate(6 * 7)")]


def test_agents_cannot_use_each_others_tools(script):
    model = script(turns=[tool_call("calculate", expression="1 + 1"), draft()])
    do_step("writer")
    assert "no tool called calculate" in model.prompts[1]


def test_invalid_draft_is_sent_back(script):
    model = script(turns=[draft(confidence=7), draft("Fixed")])
    assert do_step()[0].output == "Fixed"
    assert "confidence" in model.prompts[1]


def test_plan_always_ends_with_the_writer(script):
    script(
        plans=[Plan(steps=[Step(agent="researcher", task="Look", needs_earlier=True)], question="")]
    )
    plan = agents.make_plan("Goal", [], [], [])
    assert [step.agent for step in plan.steps] == ["researcher", "writer"]


def test_supervisor_sees_what_the_tools_returned(script):
    turns = [tool_call("calculate", expression="6 * 7"), draft("It is 42"), draft("Done")]
    steps = [
        Step(agent="analyst", task="Work it out", needs_earlier=True),
        Step(agent="writer", task="Write", needs_earlier=True),
    ]
    model = script(plans=[Plan(steps=steps, question="")], turns=turns, reviews=[ACCEPT, ACCEPT])
    service.execute_run(store.create_run("Goal"))
    assert "## What the agent found\ncalculate(6 * 7)\n42" in model.prompts[3]
    assert "What the agent found" not in model.prompts[5]


def test_plan_with_steps_does_not_wait_for_an_answer(script):
    steps = [Step(agent="writer", task="Write", needs_earlier=True)]
    script(plans=[Plan(steps=steps, question="Shall I start?")])
    assert agents.make_plan("Goal", ["notes.md"], [], []).question == ""


@pytest.mark.parametrize("nothing", ["None", "n/a", " none. ", None])
def test_question_that_says_nothing_is_empty(nothing):
    assert Draft(output="Done", confidence=1, question=nothing).question == ""
    assert Plan(steps=[], question=nothing).question == ""


def test_agent_is_told_when_its_last_turn_comes(script):
    search = tool_call("search_documents", query="x")
    model = script(turns=[search, search, draft("What I have")])
    assert do_step()[0].output == "What I have"
    assert model.prompts[2] == agents.LAST_TURN


def test_step_without_a_task_gets_the_goal(script):
    script(plans=[Plan(steps=[Step(agent="writer", task=" ", needs_earlier=True)], question="")])
    assert agents.make_plan("Goal", [], [], []).steps[0].task == "Goal"


@pytest.mark.parametrize("allowed", [True, False])
def test_web_search_can_be_turned_off(script, monkeypatch, allowed):
    monkeypatch.setattr(agents.get_settings(), "web_search", allowed)
    monkeypatch.setattr(agents.tools.httpx, "post", lambda *a, **k: pytest.fail("went online"))
    if allowed:
        monkeypatch.setattr(agents.tools, "run_tool", lambda *a: "Found it")
    model = script(turns=[tool_call("search_web", query="x"), draft("Done")])
    do_step("researcher")
    assert model.turns == []


@pytest.mark.parametrize("repeated", ["goal", "Work it out?"])
def test_repeating_the_task_is_not_a_question(script, repeated):
    script(turns=[draft("42", question=repeated)])
    assert do_step()[0].question == ""


def test_everyone_is_told_todays_date(script):
    today = date.today().strftime("%d %B %Y")
    model = script(turns=[draft("Done")], reviews=[ACCEPT])
    agents.make_plan("Goal", [], [], [])
    do_step()
    agents.review({"agent": "writer", "task": "Write"}, "Goal", [], [], "", "Done")
    assert len(model.instructions) == 3
    assert all(today in text for text in model.instructions)
