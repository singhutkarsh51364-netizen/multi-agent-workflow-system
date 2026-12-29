"""What the app and the command line can do: start a run, reply to it, retry it."""

import logging
import threading

from langgraph.types import Command

from agentflow import llm, store
from agentflow.config import get_settings
from agentflow.costs import CostCounter
from agentflow.database import Run
from agentflow.errors import UserError
from agentflow.graph import build_graph

logger = logging.getLogger(__name__)

# What a person can do about a waiting run, by what the run asks for.
ACTIONS = {"answer": ("answer", "approve", "stop"), "plan": ("approve", "stop")}
MAX_STEPS = 10

# Runs that work at the same time inside the app. A model on a laptop answers one at a time anyway.
_slots = threading.Semaphore(2)


def start_run(
    goal: str, workspace_id: str = "", user_id: str = "", check_plan: bool = False
) -> str:
    goal = goal.strip()
    if not goal:
        raise UserError("Write a goal first.")
    run_id = store.create_run(goal, workspace_id, user_id, check_plan)
    _dispatch(run_id)
    return run_id


def reply_to_run(
    run_id: str,
    action: str,
    message: str = "",
    user_id: str = "",
    steps: list[dict] | None = None,
) -> None:
    """Steps are a changed plan, for a run that asks for a look at its plan."""
    message = message.strip()
    asks = store.get_run(run_id).asks
    if action not in ACTIONS[asks]:
        raise UserError("This run needs something else now. Reload the page.")
    if action == "answer" and not message:
        raise UserError("Write an answer first.")
    reply = {"action": action, "message": message, "by": user_id}
    if asks == "plan" and steps is not None:
        reply["steps"] = _check_steps(steps)
    if not store.save_reply(run_id, reply):
        raise UserError("This run is no longer waiting. Somebody may have answered it already.")
    _dispatch(run_id)


def _check_steps(steps: list[dict]) -> list[dict]:
    if not 1 <= len(steps) <= MAX_STEPS:
        raise UserError(f"A plan has 1 to {MAX_STEPS} steps.")
    steps = [{**step, "task": step["task"].strip()} for step in steps]
    if not all(step["task"] for step in steps):
        raise UserError("Every step needs a task.")
    if steps[-1]["agent"] != "writer":
        raise UserError("The last step has to be the writer's, because it becomes the answer.")
    return steps


def retry_run(run_id: str) -> None:
    if not store.requeue_run(run_id):
        raise UserError("Only a failed or stuck run can be retried.")
    _dispatch(run_id)


def execute_run(run_id: str) -> None:
    """Do the work: move a run forward until it finishes, fails, or needs a human."""
    if not store.claim_run(run_id):
        logger.info("Run %s is not queued, skipping.", run_id)
        return
    try:
        _advance(run_id)
    except Exception as error:
        logger.exception("Run %s failed", run_id)
        store.update_run(run_id, status="failed", error=llm.explain(error))


def _execute_in_turn(run_id: str) -> None:
    with _slots:
        execute_run(run_id)


def _advance(run_id: str) -> None:
    run = store.get_run(run_id)
    config = {
        "configurable": {
            "thread_id": run_id,
            "workspace_id": run.workspace_id,
            "check_plan": run.check_plan,
        },
        "recursion_limit": 200,
        "callbacks": [CostCounter(run_id)],
    }

    with store.open_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)
        saved = graph.get_state(config)
        if saved.created_at is None:
            graph_input = {"goal": run.goal}
        elif saved.interrupts:
            graph_input = Command(resume=run.reply)
        else:
            graph_input = None  # a retry: carry on from the last finished node

        for event in graph.stream(graph_input, config, stream_mode="custom"):
            _record(run, **event)
        saved = graph.get_state(config)

    if saved.interrupts:
        # Runs that were paused by an older version don't say what they ask for.
        handoff = {"asks": "answer", **saved.interrupts[0].value}
        store.add_event(run_id, "handoff", "human", handoff["question"])
        store.update_run(run_id, status="waiting", reply=None, **handoff)
        return
    status = "stopped" if saved.values.get("stopped") else "done"
    answer = saved.values.get("answer", "")
    store.update_run(run_id, status=status, answer=answer, question="", draft="")


def _record(run: Run, progress: dict, **event) -> None:
    if event.get("kind") == "human" and run.reply:
        event["user_id"] = run.reply.get("by", "")
    if event:
        store.add_event(run.id, **event)
    if progress:
        store.update_run(run.id, **progress)


def _dispatch(run_id: str) -> None:
    if get_settings().queue == "inline":
        threading.Thread(target=_execute_in_turn, args=(run_id,), daemon=True).start()
        return

    from agentflow.worker import run_workflow

    try:
        run_workflow.delay(run_id)
    except run_workflow.OperationalError as error:
        # Without this the run would sit in "queued" with no job behind it.
        store.update_run(run_id, status="failed", error=f"Could not reach the queue: {error}")
