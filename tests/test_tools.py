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


def fake_web(monkeypatch, status, body):
    asked = {}

    def post(url, **kwargs):
        asked.update(kwargs)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    return asked


def test_web_results_name_their_address(monkeypatch):
    page = {"title": "Metro", "url": "https://w/metro", "content": "Opens at 6"}
    asked = fake_web(monkeypatch, 200, {"results": [page]})
    assert tools.search_web.invoke({"query": "metro"}) == "Metro (https://w/metro)\nOpens at 6"
    assert asked["headers"] == {"X-Tavily-Access-Mode": "keyless"}


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"results": []}, "No matching pages."),
        (200, {"message": "Get a key"}, "Error: web search is not available"),
        (429, {"detail": {"error": "Slow down"}}, "Error: the web search limit"),
        (401, {"detail": {"error": "Bad key"}}, "Error: the TAVILY_API_KEY"),
        (500, {}, "Error:"),
    ],
)
def test_web_search_problems_become_messages(monkeypatch, status, body, expected):
    fake_web(monkeypatch, status, body)
    call = {"name": "search_web", "args": {"query": "x"}}
    assert tools.run_tool(call, [tools.search_web], "").startswith(expected)
