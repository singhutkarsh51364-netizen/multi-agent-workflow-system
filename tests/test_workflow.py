"""Whole runs, from a goal to an answer, with the model's replies scripted."""

import pytest
from conftest import ACCEPT, ESCALATE, REVISE, draft
from langchain_core.messages import AIMessage

from agentflow import memory, service, store
from agentflow.agents import Plan, Step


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
    steps = [Step(agent="researcher", task="Look"), Step(agent="writer", task="Write")]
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
    clear = Plan(steps=[Step(agent="writer", task="Write")], question="")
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
    steps = [Step(agent="researcher", task="Look"), Step(agent="writer", task="Write")]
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
