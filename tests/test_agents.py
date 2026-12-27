from conftest import draft
from langchain_core.messages import AIMessage

from agentflow import agents
from agentflow.agents import Plan, Step


def do_step(agent="analyst"):
    calls = []
    result = agents.do_step(
        {"agent": agent, "task": "Work it out"},
        goal="Goal",
        earlier=[],
        memories=[],
        human_notes=[],
        previous_output="",
        feedback="",
        max_rounds=3,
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
    script(plans=[Plan(steps=[Step(agent="researcher", task="Look")], question="")])
    plan = agents.make_plan("Goal", [], [])
    assert [step.agent for step in plan.steps] == ["researcher", "writer"]
