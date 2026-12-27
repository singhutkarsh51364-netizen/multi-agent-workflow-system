from pathlib import Path

from streamlit.testing.v1 import AppTest

from agentflow import service, store

APP = str(Path(__file__).parent.parent / "app.py")


def open_run(run_id):
    app = AppTest.from_file(APP, default_timeout=20)
    app.query_params["run"] = run_id
    return app.run()


def button(app, label):
    return next(item for item in app.button if item.label == label)


def test_start_page_and_empty_goal():
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    button(app, "Start").click().run()
    assert app.warning[0].value == "Write a goal first."


def test_answering_a_handoff_sends_the_reply(monkeypatch):
    monkeypatch.setattr(service, "_dispatch", lambda run_id: None)
    run_id = store.create_run("Explain quantum chips")
    service.execute_run(run_id)

    app = open_run(run_id)
    assert not app.exception
    app.text_area(key=f"answer-{run_id}").input("Qubits are fragile").run()
    button(app, "Send answer").click().run()

    run = store.get_run(run_id)
    assert run.status == "queued"
    assert run.reply == {"action": "answer", "message": "Qubits are fragile"}
