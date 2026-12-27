"""What the app and the command line can do: start a run, reply to it, retry it."""

import logging
import threading

from langgraph.types import Command

from agentflow import store
from agentflow.config import get_settings
from agentflow.graph import build_graph

logger = logging.getLogger(__name__)

ACTIONS = ("answer", "approve", "stop")


def start_run(goal: str) -> str:
    goal = goal.strip()
    if not goal:
        raise ValueError("Write a goal first.")
    run_id = store.create_run(goal)
    _dispatch(run_id)
    return run_id


def reply_to_run(run_id: str, action: str, message: str = "") -> None:
    message = message.strip()
    if action not in ACTIONS:
        raise ValueError(f"Unknown action: {action}")
    if action == "answer" and not message:
        raise ValueError("Write an answer first.")
    if not store.save_reply(run_id, {"action": action, "message": message}):
        raise ValueError("This run is not waiting for a reply.")
    _dispatch(run_id)


def retry_run(run_id: str) -> None:
    if not store.requeue_run(run_id):
        raise ValueError("Only a failed or stuck run can be retried.")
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
        store.update_run(run_id, status="failed", error=str(error) or type(error).__name__)


def _advance(run_id: str) -> None:
    run = store.get_run(run_id)
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 200}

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
            store.add_event(run_id, **event)
        saved = graph.get_state(config)

    if saved.interrupts:
        handoff = saved.interrupts[0].value
        store.add_event(run_id, "handoff", "human", handoff["question"])
        store.update_run(run_id, status="waiting", reply=None, **handoff)
        return
    status = "stopped" if saved.values.get("stopped") else "done"
    answer = saved.values.get("answer", "")
    store.update_run(run_id, status=status, answer=answer, question="", draft="")


def _dispatch(run_id: str) -> None:
    if get_settings().queue == "inline":
        threading.Thread(target=execute_run, args=(run_id,), daemon=True).start()
        return

    from agentflow.worker import run_workflow

    try:
        run_workflow.delay(run_id)
    except run_workflow.OperationalError as error:
        # Without this the run would sit in "queued" with no job behind it.
        store.update_run(run_id, status="failed", error=f"Could not reach the queue: {error}")
