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

ACTIONS = ("answer", "approve", "stop")

# Runs that work at the same time inside the app. A model on a laptop answers one at a time anyway.
_slots = threading.Semaphore(2)


def start_run(goal: str, workspace_id: str = "", user_id: str = "") -> str:
    goal = goal.strip()
    if not goal:
        raise UserError("Write a goal first.")
    run_id = store.create_run(goal, workspace_id, user_id)
    _dispatch(run_id)
    return run_id


def reply_to_run(run_id: str, action: str, message: str = "", user_id: str = "") -> None:
    message = message.strip()
    if action not in ACTIONS:
        raise UserError(f"Unknown action: {action}")
    if action == "answer" and not message:
        raise UserError("Write an answer first.")
    if not store.save_reply(run_id, {"action": action, "message": message, "by": user_id}):
        raise UserError("This run is no longer waiting. Somebody may have answered it already.")
    _dispatch(run_id)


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
        "configurable": {"thread_id": run_id, "workspace_id": run.workspace_id},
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
        handoff = saved.interrupts[0].value
        store.add_event(run_id, "handoff", "human", handoff["question"])
        store.update_run(run_id, status="waiting", reply=None, **handoff)
        return
    status = "stopped" if saved.values.get("stopped") else "done"
    answer = saved.values.get("answer", "")
    store.update_run(run_id, status=status, answer=answer, question="", draft="")


def _record(run: Run, progress: dict, **event) -> None:
    if event["kind"] == "human" and run.reply:
        event["user_id"] = run.reply.get("by", "")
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
