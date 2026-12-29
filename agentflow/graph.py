"""How the team works together, as a LangGraph graph.

recall -> plan -> (confirm) -> work -> review -> (next step) work ... -> remember
             \\___________________\\_______\\__ human __/

Any stage can hand over to the human. LangGraph saves the state after every node, so a run can
wait days for a reply, or carry on after a crash, without repeating finished steps.
"""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Literal, TypedDict

from langgraph.config import get_config, get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agentflow import agents, memory
from agentflow.config import get_settings

MAX_DOCUMENT_NAMES = 50
USE_ANSWER = "The human has answered your question. Finish the step with what they told us."
USE_JUDGEMENT = "Go ahead with your best judgement, and state any assumption you make."


class State(TypedDict, total=False):
    goal: str
    memories: list[str]
    human_notes: list[str]
    plan: list[dict]
    results: list[dict]  # accepted work, one entry per finished step
    started: dict[int, dict]  # first tries of steps that were done at the same time, by position
    draft: str  # work on the current step that is not accepted yet
    sources: list[str]  # where the facts in the draft came from
    findings: str  # what the agent's tools returned while it worked on the draft
    feedback: str
    revisions: int
    answered: bool  # the human has already helped with the current step
    question: str
    answer: str
    stopped: bool


def log(kind: str, agent: str, message: str, **progress) -> None:
    """Add a line to the run's timeline. Progress is saved on the run itself, for the app."""
    get_stream_writer()({"kind": kind, "agent": agent, "message": message, "progress": progress})


def _show(**progress) -> None:
    """Save progress on the run without a line in its timeline."""
    get_stream_writer()({"progress": progress})


def _workspace_id() -> str:
    return get_config()["configurable"]["workspace_id"]


def recall(state: State) -> State:
    memories = memory.recall(state["goal"], _workspace_id())
    if memories:
        log("memory", "memory", f"Found {len(memories)} similar run(s) from before.")
    return {"memories": memories, "human_notes": [], "plan": [], "results": []}


def plan(state: State) -> Command[Literal["confirm", "work", "human"]]:
    stored = memory.list_documents(_workspace_id())
    made = agents.make_plan(
        state["goal"],
        documents=[document.name for document in stored[:MAX_DOCUMENT_NAMES]],
        memories=state["memories"],
        human_notes=state["human_notes"],
    )
    if made.question:
        return Command(goto="human", update={"question": made.question})

    steps = [step.model_dump() for step in made.steps]
    lines = [f"{number}. {step['agent']}: {step['task']}" for number, step in enumerate(steps, 1)]
    log("plan", "planner", "\n".join(lines), plan=steps)
    check = get_config()["configurable"].get("check_plan")
    goto = "confirm" if check else "work"
    return Command(goto=goto, update={"plan": steps, **_fresh_step()})


def confirm(state: State) -> Command[Literal["work", "__end__"]]:
    """Let a person change the plan before any work starts."""
    question = "Check the plan, and change it if you like."
    reply = interrupt({"asks": "plan", "question": question, "draft": ""})
    if reply["action"] == "stop":
        log("human", "human", "Stopped the run.")
        return Command(goto=END, update={"stopped": True})
    steps = reply.get("steps") or state["plan"]
    changed = steps != state["plan"]
    log("human", "human", "Changed the plan." if changed else "Approved the plan.", plan=steps)
    return Command(goto="work", update={"plan": steps})


def work(state: State) -> Command[Literal["review", "human"]]:
    position = len(state["results"])
    started = dict(state.get("started") or {})
    if position not in started:
        together = _steps_to_do_now(state)
        _show(step=position, together=len(together))
        started |= _try_together(state, together)
    else:
        _show(step=position, together=1)

    tried = started.pop(position)
    update = {**tried, "started": started}
    question = update.pop("question")
    if question:
        return Command(goto="human", update={**update, "question": question})
    return Command(goto="review", update=update)


def _steps_to_do_now(state: State) -> list[int]:
    """The current step, and those right after it that don't need its result."""
    first = len(state["results"])
    if state["feedback"]:
        return [first]  # another try at one step
    together = [first]
    for position in range(first + 1, len(state["plan"])):
        # Plans made by an older version don't have needs_earlier.
        if state["plan"][position].get("needs_earlier", True):
            break
        together.append(position)
    return together[: get_settings().parallel_steps]


def _try_together(state: State, positions: list[int]) -> dict[int, dict]:
    if len(positions) == 1:
        return {positions[0]: _try_step(state, positions[0])}
    with ThreadPoolExecutor(len(positions)) as pool:
        # Each thread gets its own copy of the context, which is how LangGraph finds the run.
        tries = {
            position: pool.submit(copy_context().run, _try_step, state, position)
            for position in positions
        }
    return {position: tried.result() for position, tried in tries.items()}


def _try_step(state: State, position: int) -> dict:
    """Let the specialist work on a step. The question is empty unless a human has to help."""
    settings = get_settings()
    step = state["plan"][position]
    log("start", step["agent"], step["task"])
    draft, findings = agents.do_step(
        step,
        goal=state["goal"],
        earlier=state["results"],
        memories=state["memories"],
        human_notes=state["human_notes"],
        previous_output=state["draft"],
        feedback=state["feedback"],
        max_rounds=settings.max_tool_rounds,
        workspace_id=_workspace_id(),
        log=log,
    )
    sources = draft.sources
    if step["agent"] == "writer" and not sources:
        # Small models forget to pass on where the facts came from.
        sources = [source for result in state["results"] for source in result.get("sources", [])]
    output = _with_sources(draft.output, sources)
    if output:
        log("draft", step["agent"], f"{output}\n\nConfidence: {draft.confidence:.0%}")

    question = ""
    unsure = draft.question or draft.confidence < settings.confidence_threshold
    # Someone who has just helped shouldn't be asked again straight away. From then on the
    # supervisor looks at the work first, and can still escalate it.
    if not output or (unsure and not state.get("answered")):
        question = draft.question or "I'm not confident in this result. Can you check it?"
    return {"draft": output, "sources": sources, "findings": findings, "question": question}


def _with_sources(output: str, sources: list[str]) -> str:
    """Name the sources under the work, except those it already mentions."""
    missing = [source for source in dict.fromkeys(sources) if source.lower() not in output.lower()]
    if not output or not missing:
        return output
    return f"{output}\n\nSources: {', '.join(missing)}"


def review(state: State) -> Command[Literal["work", "human", "remember"]]:
    result = agents.review(
        _current_step(state),
        goal=state["goal"],
        earlier=state["results"],
        human_notes=state["human_notes"],
        findings=state.get("findings", ""),
        output=state["draft"],
    )
    log("review", "supervisor", f"{result.verdict.capitalize()}. {result.feedback}".strip())

    if result.verdict == "accept":
        return _accept_draft(state)
    if result.verdict == "escalate":
        question = result.feedback or "The supervisor wants you to check this result."
        return Command(goto="human", update={"question": question})
    if state["revisions"] >= get_settings().max_revisions:
        question = f"The supervisor is still not satisfied: {result.feedback}"
        return Command(goto="human", update={"question": question})
    return Command(
        goto="work",
        update={"feedback": result.feedback, "revisions": state["revisions"] + 1},
    )


def human(state: State) -> Command[Literal["plan", "work", "remember", "__end__"]]:
    # LangGraph runs this node again from the top on resume, so nothing may come before interrupt.
    reply = interrupt(
        {"asks": "answer", "question": state["question"], "draft": state.get("draft", "")}
    )
    action, message = reply["action"], reply.get("message", "")
    log("human", "human", {"stop": "Stopped the run.", "approve": "Approved."}.get(action, message))

    if action == "stop":
        return Command(goto=END, update={"stopped": True, "question": ""})
    if action == "approve" and state.get("draft"):
        return _accept_draft(state)

    note = message if action == "answer" else USE_JUDGEMENT
    asked = state["question"]
    update = {
        "human_notes": [*state["human_notes"], f"Asked: {asked} Answered: {note}"],
        "question": "",
    }
    if not state["plan"]:
        return Command(goto="plan", update=update)
    # The agent tries again with the answer, and gets its full number of revisions back.
    return Command(
        goto="work", update={**update, "feedback": USE_ANSWER, "revisions": 0, "answered": True}
    )


def remember(state: State) -> State:
    run_id = get_config()["configurable"]["thread_id"]
    answer = state["results"][-1]["output"]
    memory.remember(run_id, state["goal"], answer, state["human_notes"], _workspace_id())
    log("done", "memory", "Saved this run to memory.", step=len(state["results"]))
    return {"answer": answer}


def _current_step(state: State) -> dict:
    return state["plan"][len(state["results"])]


def _fresh_step() -> dict:
    return {
        "draft": "",
        "sources": [],
        "findings": "",
        "feedback": "",
        "revisions": 0,
        "answered": False,
        "question": "",
    }


def _accept_draft(state: State) -> Command:
    results = [
        *state["results"],
        {
            **_current_step(state),
            "output": state["draft"],
            "sources": state.get("sources", []),
        },
    ]
    finished = len(results) == len(state["plan"])
    return Command(
        goto="remember" if finished else "work",
        update={"results": results, **_fresh_step()},
    )


def build_graph(checkpointer):
    graph = StateGraph(State)
    for node in (recall, plan, confirm, work, review, human, remember):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "recall")
    graph.add_edge("recall", "plan")
    graph.add_edge("remember", END)
    return graph.compile(checkpointer=checkpointer)
