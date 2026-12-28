import sys

import pytest

from agentflow import accounts, cli, memory, store


def agentflow(monkeypatch, *arguments):
    monkeypatch.setattr(sys, "argv", ["agentflow", *map(str, arguments)])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    return stopped.value.code


def test_the_terminal_uses_the_only_persons_workspace(monkeypatch):
    user = accounts.sign_up("Asha", "asha@example.com", "correct horse")
    workspace, _ = accounts.list_workspaces(user.id)[0]
    assert agentflow(monkeypatch, "add", "samples/remote-work-policy.md") == 0
    assert agentflow(monkeypatch, "run", "What is the remote work budget?") == 0
    assert len(memory.list_documents(workspace.id)) == 1
    assert store.list_runs(workspace.id)[0].created_by == user.id


def test_the_terminal_asks_who_you_are_when_several_people_have_accounts(monkeypatch):
    accounts.sign_up("Asha", "asha@example.com", "correct horse")
    accounts.sign_up("Ravi", "ravi@example.com", "correct horse")
    assert "--email" in agentflow(monkeypatch, "run", "Hi")
    assert "no account" in agentflow(monkeypatch, "run", "Hi", "--email", "x@example.com")
    good = ("add", "samples/remote-work-policy.md", "--email", "ravi@example.com")
    assert agentflow(monkeypatch, *good) == 0


def test_resetting_a_password(monkeypatch, capsys):
    user = accounts.sign_up("Asha", "asha@example.com", "correct horse")
    token = accounts.open_login(user.id)
    monkeypatch.setattr("getpass.getpass", lambda prompt: "a new password")
    monkeypatch.setattr(sys, "argv", ["agentflow", "reset-password", "asha@example.com"])
    cli.main()
    assert accounts.check_password("asha@example.com", "a new password")
    assert accounts.user_for(token) is None
