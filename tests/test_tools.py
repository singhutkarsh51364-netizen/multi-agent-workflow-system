import httpx
import pytest

from agentflow import memory, tools


@pytest.mark.parametrize(
    ("expression", "expected"),
    [("(1200 * 0.18) / 12", "18.0"), ("-2 ** 2", "-4"), ("7 // 2 + 7 % 2", "4")],
)
def test_calculate(expression, expected):
    assert tools.calculate.invoke({"expression": expression}) == expected


@pytest.mark.parametrize(
    "expression",
    ["__import__('os').getcwd()", "9 ** 9 ** 9", "1 / 0", "True + 1", "2 +", "(-8) ** 0.5"],
)
def test_calculate_problems_become_messages(expression):
    call = {"name": "calculate", "args": {"expression": expression}}
    assert tools.run_tool(call, [tools.calculate], "").startswith("Error:")


def fake_wikipedia(monkeypatch, body):
    def get(url, **kwargs):
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)


def test_wikipedia_results_are_in_search_order(monkeypatch):
    pages = [
        {"title": "Second", "index": 2, "fullurl": "https://w/2", "extract": "B"},
        {"title": "First", "index": 1, "fullurl": "https://w/1", "extract": "A"},
    ]
    fake_wikipedia(monkeypatch, {"query": {"pages": pages}})
    result = tools.search_wikipedia.invoke({"query": "x"})
    assert result.startswith("First (https://w/1)\nA")


def test_wikipedia_without_results(monkeypatch):
    fake_wikipedia(monkeypatch, {"batchcomplete": True})
    assert tools.search_wikipedia.invoke({"query": "x"}) == "No matching articles."


def test_an_agent_cannot_choose_another_workspace():
    memory.add_document("secret.md", ["Salary budget"], "team-a")
    call = {"name": "search_documents", "args": {"query": "budget", "workspace_id": "team-a"}}
    assert "Salary" not in tools.run_tool(call, [tools.search_documents], "team-b")
    assert "Salary" in tools.run_tool(call, [tools.search_documents], "team-a")
    assert "workspace_id" not in tools.search_documents.tool_call_schema.model_json_schema()
