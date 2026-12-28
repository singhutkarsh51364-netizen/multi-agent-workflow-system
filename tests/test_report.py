from agentflow import memory, service, store
from agentflow.database import Run
from agentflow.report import build_report, report_name


def test_report_has_the_answer_and_the_human_reply():
    run_id = store.create_run("Explain\nquantum chips")
    service.execute_run(run_id)
    store.save_reply(run_id, {"action": "answer", "message": "Qubits are fragile\nand cold"})
    service.execute_run(run_id)

    run = store.get_run(run_id)
    report = build_report(run, store.list_events(run_id))
    assert report.startswith("# Explain quantum chips\n")
    assert run.answer in report
    assert "- **The plan:**\n  1. researcher:" in report
    assert "- **The team asked:** Your documents don't cover this goal." in report
    assert "- **You:** Qubits are fragile\n  and cold" in report


def test_unfinished_run_has_no_answer_section():
    run_id = store.create_run("Explain quantum chips")
    service.execute_run(run_id)
    report = build_report(store.get_run(run_id), store.list_events(run_id))
    assert "Status: waiting" in report
    assert "## Answer" not in report


def test_report_name_is_safe():
    assert report_name(Run(goal="What's in ../budget: 2026?")) == "what-s-in-budget-2026.md"
    assert report_name(Run(goal="बजट क्या है?")) == "report.md"


def test_command_line_saves_a_report(tmp_path, monkeypatch, capsys):
    from agentflow import cli

    memory.add_document("policy.md", ["Remote work budget is ₹25,000."])
    path = tmp_path / "report.md"
    monkeypatch.setattr("sys.argv", ["agentflow", "run", "Remote work budget", "--save", str(path)])
    try:
        cli.main()
    except SystemExit as done:
        assert done.code == 0
    assert "₹25,000" in path.read_text(encoding="utf-8")
    assert "Saved the report" in capsys.readouterr().out
