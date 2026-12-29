"""Whole runs, from a goal to an answer, with the model's replies scripted."""

from threading import Barrier

import pytest
from conftest import ACCEPT, ESCALATE, REVISE, draft
from langchain_core.messages import AIMessage

from agentflow import agents, graph, memory, service, store
from agentflow.agents import Draft, Plan, Step
from agentflow.config import get_settings


def run(goal="Test goal"):
    run_id = store.create_run(goal)
    service.execute_run(run_id)
    return store.get_run(run_id)


def reply(run_id, action, message=""):
    assert store.save_reply(run_id, {"action": action, "message": message})
    service.execute_run(run_id)
    return store.get_run(run_id)


def test_accepted_work_becomes_the_answer(script):
    script(turns=[draft("The answer")], reviews=[ACCEPT])
    finished = run()
    assert (finished.status, finished.answer) == ("done", "The answer")
    assert memory.recall("Test goal")


def test_later_steps_see_earlier_results(script):
    steps = [
        Step(agent="researcher", task="Look", needs_earlier=True),
        Step(agent="writer", task="Write", needs_earlier=True),
    ]
    model = script(
        plans=[Plan(steps=steps, question="")],
        turns=[draft("Finding one"), draft("Final")],
        reviews=[ACCEPT, ACCEPT],
    )
    assert run().answer == "Final"
    assert "Finding one" in model.prompts[3]


def test_supervisor_feedback_reaches_the_agent(script):
    model = script(turns=[draft("First"), draft("Second")], reviews=[REVISE, ACCEPT])
    assert run().answer == "Second"
    assert "Add a source" in model.prompts[3]
    assert "First" in model.prompts[3]


def test_too_many_revisions_go_to_a_human(script):
    script(turns=[draft()] * 3, reviews=[REVISE] * 3)
    waiting = run()
    assert waiting.status == "waiting"
    assert "Add a source" in waiting.question


def test_low_confidence_goes_to_a_human_before_review(script):
    script(turns=[draft("Maybe", confidence=0.3)])
    waiting = run()
    assert (waiting.status, waiting.draft) == ("waiting", "Maybe")


def test_answer_is_used_and_can_be_followed_by_another_question(script):
    model = script(
        turns=[draft(question="Which city?"), draft("Pune plan"), draft("Final plan")],
        reviews=[ESCALATE, ACCEPT],
    )
    first = run()
    assert first.question == "Which city?"

    second = reply(first.id, "answer", "Pune")
    assert (second.status, second.question) == ("waiting", "Which year do you mean?")
    assert "Pune" in model.prompts[2]

    finished = reply(first.id, "answer", "2026")
    assert (finished.status, finished.answer) == ("done", "Final plan")
    assert "Pune" in memory.recall("Test goal")[0]


def test_agent_that_was_just_helped_goes_to_the_supervisor(script):
    model = script(
        turns=[draft(question="Who won?"), draft("Mumbai won", question="Are you sure?")],
        reviews=[ACCEPT],
    )
    finished = reply(run().id, "answer", "Mumbai")
    assert (finished.status, finished.answer) == ("done", "Mumbai won")
    assert "The human has answered your question" in model.prompts[2]


def test_approve_keeps_the_draft(script):
    script(turns=[draft("Good enough", confidence=0.1)])
    finished = reply(run().id, "approve")
    assert (finished.status, finished.answer) == ("done", "Good enough")


def test_stop_ends_the_run_and_is_not_remembered(script):
    script(turns=[draft(confidence=0.1)])
    assert reply(run().id, "stop").status == "stopped"
    assert memory.recall("Test goal") == []


def test_planner_can_ask_before_planning(script):
    unclear = Plan(steps=[], question="Which product?")
    clear = Plan(steps=[Step(agent="writer", task="Write", needs_earlier=True)], question="")
    model = script(plans=[unclear, clear], turns=[draft("Done")], reviews=[ACCEPT])
    waiting = run()
    assert waiting.question == "Which product?"
    assert reply(waiting.id, "answer", "The blue one").status == "done"
    assert "The blue one" in model.prompts[1]


def test_refusal_goes_to_a_human(script):
    script(turns=[AIMessage("", response_metadata={"stop_reason": "refusal"})])
    waiting = run()
    assert waiting.status == "waiting"
    assert "declined" in waiting.question


def test_agent_that_never_finishes_goes_to_a_human(script):
    script(turns=[AIMessage("Still thinking")] * 6)
    assert run().status == "waiting"


def test_retry_continues_from_the_failed_step(script):
    steps = [
        Step(agent="researcher", task="Look", needs_earlier=True),
        Step(agent="writer", task="Write", needs_earlier=True),
    ]
    model = script(
        plans=[Plan(steps=steps, question="")],
        turns=[draft("Finding"), RuntimeError("API is down"), draft("Final")],
        reviews=[ACCEPT, ACCEPT],
    )
    failed = run()
    assert (failed.status, failed.error) == ("failed", "API is down")

    assert store.requeue_run(failed.id)
    service.execute_run(failed.id)
    finished = store.get_run(failed.id)
    assert (finished.status, finished.answer, finished.error) == ("done", "Final", "")
    assert model.turns == []


def test_failure_after_a_reply_does_not_lose_the_reply(script):
    model = script(
        turns=[draft(question="Which city?"), RuntimeError("API is down"), draft("Final")],
        reviews=[ACCEPT],
    )
    failed = reply(run().id, "answer", "Pune")
    assert failed.status == "failed"
    store.requeue_run(failed.id)
    service.execute_run(failed.id)
    assert store.get_run(failed.id).answer == "Final"
    assert "Pune" in model.prompts[3]


def test_duplicate_job_does_nothing(script):
    script(turns=[draft("Once")], reviews=[ACCEPT])
    finished = run()
    service.execute_run(finished.id)
    assert store.get_run(finished.id).status == "done"


def test_only_waiting_runs_take_replies(script):
    script(turns=[draft()], reviews=[ACCEPT])
    finished = run()
    with pytest.raises(ValueError, match="no longer waiting"):
        service.reply_to_run(finished.id, "approve")
    with pytest.raises(ValueError, match="retried"):
        service.retry_run(finished.id)


def test_demo_mode_hands_off_then_finishes():
    waiting = run("Explain quantum chips")
    assert waiting.status == "waiting"
    assert "Qubits are fragile" in reply(waiting.id, "answer", "Qubits are fragile").answer


def test_demo_mode_uses_documents():
    memory.add_document("policy.md", ["Remote work budget is 25,000 rupees."])
    finished = run("What is the remote work budget?")
    assert finished.status == "done"
    assert "25,000" in finished.answer


def test_the_plan_can_be_changed_before_work_starts(script):
    model = script(turns=[draft("Finding"), draft("Final")], reviews=[ACCEPT, ACCEPT])
    run_id = store.create_run("Test goal", check_plan=True)
    service.execute_run(run_id)
    waiting = store.get_run(run_id)
    assert (waiting.status, waiting.asks) == ("waiting", "plan")
    assert len(model.prompts) == 1  # only the planner has worked

    steps = [{"agent": "researcher", "task": "Look in the attic"}, waiting.plan[0]]
    store.save_reply(run_id, {"action": "approve", "steps": steps})
    service.execute_run(run_id)
    finished = store.get_run(run_id)
    assert (finished.status, finished.answer, finished.plan) == ("done", "Final", steps)
    assert "Look in the attic" in model.prompts[1]
    assert store.list_events(run_id)[2].message == "Changed the plan."


@pytest.mark.parametrize(("action", "status"), [("approve", "done"), ("stop", "stopped")])
def test_the_plan_can_be_kept_or_refused(script, action, status):
    script(turns=[draft("Final")], reviews=[ACCEPT])
    run_id = store.create_run("Test goal", check_plan=True)
    service.execute_run(run_id)
    assert reply(run_id, action).status == status


def city(name, needs_earlier=False):
    return Step(agent="researcher", task=f"Look up {name}", needs_earlier=needs_earlier)


WRITE = Step(agent="writer", task="Write", needs_earlier=True)


@pytest.fixture
def city_guide(monkeypatch):
    """Three lookups that only finish if they are all being worked on at the same time."""
    tasks, everybody = [], Barrier(3, timeout=5)

    def do_step(step, **context):
        tasks.append(step["task"])
        if step["agent"] == "writer":
            facts = ", ".join(result["output"] for result in context["earlier"])
            return Draft(output=facts, confidence=1), ""
        if not context["feedback"]:
            everybody.wait()
        context["log"]("tool", "researcher", step["task"])
        name = step["task"].split()[-1]
        unsure = name == "Delhi" and not context["human_notes"]
        question = "Old or New Delhi?" if unsure else ""
        return Draft(output=f"{name} facts", confidence=1, question=question), ""

    monkeypatch.setattr(agents, "do_step", do_step)
    return tasks


def test_independent_steps_run_at_the_same_time(script, city_guide):
    plan = Plan(steps=[city("Pune"), city("Delhi"), city("Goa"), WRITE], question="")
    script(plans=[plan], reviews=[ACCEPT] * 4)
    waiting = run()
    # Pune is accepted first, then Delhi asks. Goa's work is kept until then.
    assert (waiting.status, waiting.question, waiting.step) == ("waiting", "Old or New Delhi?", 1)
    finished = reply(waiting.id, "answer", "New Delhi")
    assert (finished.status, finished.answer) == ("done", "Pune facts, Delhi facts, Goa facts")
    assert sorted(city_guide) == sorted(
        ["Look up Pune", "Look up Delhi", "Look up Goa", "Look up Delhi", "Write"]
    )
    assert len([e for e in store.list_events(finished.id) if e.kind == "tool"]) == 4


@pytest.mark.parametrize(
    ("needs", "limit", "expected"),
    [([True, True], 3, [0]), ([False, True], 3, [0, 1]), ([False, False], 2, [0, 1])],
)
def test_which_steps_run_together(monkeypatch, needs, limit, expected):
    monkeypatch.setattr(get_settings(), "max_parallel_steps", limit)
    steps = [city("Pune"), *(city("Goa", need) for need in needs), WRITE]
    state = {"plan": [step.model_dump() for step in steps], "results": [], "feedback": ""}
    assert graph._steps_to_do_now(state) == expected
    assert graph._steps_to_do_now({**state, "feedback": "Fix it"}) == [0]
    monkeypatch.setattr(get_settings(), "llm_provider", "ollama")
    assert graph._steps_to_do_now(state) == [0]


def test_the_answer_names_the_sources_the_writer_forgot(script):
    steps = [city("Pune"), WRITE]
    found = draft(
        "Pune has a metro [guide.pdf, page 2]", sources=["guide.pdf, page 2", "https://w"]
    )
    script(
        plans=[Plan(steps=steps, question="")],
        turns=[found, draft("Yes, it has a metro.")],
        reviews=[ACCEPT, ACCEPT],
    )
    assert run().answer == "Yes, it has a metro.\n\nSources: guide.pdf, page 2, https://w"
