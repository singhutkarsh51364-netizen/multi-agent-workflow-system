"""The web app. Start it with: streamlit run app.py"""

import streamlit as st

from agentflow import documents, memory, service, store
from agentflow.config import get_settings
from agentflow.report import build_report, report_name

STATUS = {
    "queued": ("Queued", "gray"),
    "running": ("Working", "blue"),
    "waiting": ("Needs you", "orange"),
    "done": ("Done", "green"),
    "stopped": ("Stopped", "gray"),
    "failed": ("Failed", "red"),
}
ICONS = {
    "memory": ":material/history:",
    "plan": ":material/checklist:",
    "start": ":material/play_arrow:",
    "tool": ":material/build:",
    "draft": ":material/draft:",
    "review": ":material/verified:",
    "handoff": ":material/front_hand:",
    "human": ":material/person:",
    "done": ":material/bookmark_added:",
}

st.set_page_config(page_title="Agentflow", page_icon=":material/hub:", layout="wide")


@st.cache_resource
def prepare_database() -> None:
    store.init_db()


def act(action, *args) -> None:
    """Run a button's action and show a problem as a message instead of a crash."""
    try:
        action(*args)
    except ValueError as error:
        st.session_state.problem = str(error)


def start_run() -> None:
    try:
        st.query_params["run"] = service.start_run(st.session_state.goal)
        st.session_state.goal = ""
    except ValueError as error:
        st.session_state.problem = str(error)


def sidebar() -> None:
    with st.sidebar:
        st.title("Agentflow")
        if get_settings().llm_provider == "demo":
            st.info("Demo mode: replies are scripted. Set LLM_PROVIDER in .env to use a real AI.")
        with st.form("new-run", border=False):
            st.text_area("What should the team work on?", key="goal")
            st.form_submit_button("Start", type="primary", on_click=start_run, width="stretch")
        with st.expander("Documents"):
            documents_panel()
        runs_list()


def documents_panel() -> None:
    uploads = st.file_uploader(
        "Add text, Markdown or PDF files", type=documents.FILE_TYPES, accept_multiple_files=True
    )
    if st.button("Add to documents", disabled=not uploads):
        for upload in uploads:
            try:
                with st.spinner(f"Reading {upload.name}"):
                    st.success(str(documents.add_file(upload.name, upload.getvalue())))
            except documents.UnreadableFile as error:
                st.error(str(error))
    for name in memory.list_documents():
        st.caption(name)


@st.fragment(run_every=3)
def runs_list() -> None:
    st.subheader("Runs")
    selected = st.query_params.get("run")
    for run in store.list_runs():
        label, color = STATUS[run.status]
        title = run.goal if len(run.goal) <= 60 else run.goal[:57] + "..."
        kind = "secondary" if run.id == selected else "tertiary"
        if st.button(f":{color}[{label}] {title}", key=run.id, type=kind, width="stretch"):
            st.query_params["run"] = run.id
            st.rerun()


@st.fragment(run_every=2)
def run_page(run_id: str) -> None:
    run = store.get_run(run_id)
    if run is None:
        st.warning("This run no longer exists.")
        return

    events = store.list_events(run_id)
    label, color = STATUS[run.status]
    st.badge(label, color=color)
    st.header(run.goal)

    if run.status == "waiting":
        handoff(run)
    if run.answer:
        with st.container(border=True):
            st.markdown(run.answer)
        st.download_button(
            "Download report",
            build_report(run, events),
            file_name=report_name(run),
            mime="text/markdown",
            icon=":material/download:",
            on_click="ignore",
        )
    if run.error:
        st.error(run.error)
    if run.can_retry:
        st.button("Try again", on_click=act, args=(service.retry_run, run.id))

    st.subheader("Timeline")
    for event in events:
        with st.container(horizontal=True, vertical_alignment="top"):
            st.markdown(f"{ICONS[event.kind]} **{event.agent.capitalize()}**", width=140)
            if event.kind == "draft":
                with st.expander("Handed in a draft"):
                    st.markdown(event.message)
            else:
                st.markdown(event.message)


def handoff(run: store.Run) -> None:
    with st.container(border=True):
        st.subheader("The team needs your help")
        st.markdown(run.question)
        if run.draft:
            with st.expander("See the work so far", expanded=True):
                st.markdown(run.draft)
        key = f"answer-{run.id}"
        st.text_area("Your answer", key=key)
        with st.container(horizontal=True):
            if st.button("Send answer", type="primary"):
                act(service.reply_to_run, run.id, "answer", st.session_state[key])
                st.rerun()
            label = "Approve as it is" if run.draft else "Use your best judgement"
            if st.button(label):
                act(service.reply_to_run, run.id, "approve")
                st.rerun()
            if st.button("Stop this run"):
                act(service.reply_to_run, run.id, "stop")
                st.rerun()


prepare_database()
sidebar()
if problem := st.session_state.pop("problem", None):
    st.warning(problem)
if run_id := st.query_params.get("run"):
    run_page(run_id)
else:
    st.header("Give the team a goal")
    st.write(
        "A planner splits it into steps, specialists do the work, and a supervisor checks each "
        "one. If anybody is unsure, the run waits here for you."
    )
