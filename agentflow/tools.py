"""The tools agents can call. All of them only read, so no call needs undoing."""

import ast
import operator
from datetime import date
from typing import Annotated

import httpx
from langchain_core.tools import BaseTool, InjectedToolArg, tool

from agentflow import memory
from agentflow.config import get_settings

WIKIPEDIA_URL = "https://en.wikipedia.org/w/api.php"
WEB_SEARCH_URL = "https://api.tavily.com/search"
MAX_EXPONENT = 1_000
MAX_DIGITS = 1_000

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


@tool
def search_documents(query: str, workspace_id: Annotated[str, InjectedToolArg]) -> str:
    """Search the documents the user has uploaded. Try this before any outside source."""
    matches = memory.search_documents(query, workspace_id)
    if not matches:
        return "No matching documents."
    return "\n\n".join(f"[{match.source}]\n{match.text}" for match in matches)


@tool
def search_wikipedia(query: str) -> str:
    """Look up background facts on Wikipedia. Use a short query, such as a name or a topic."""
    response = httpx.get(
        WIKIPEDIA_URL,
        params={
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": 3,
            "prop": "extracts|info",
            "inprop": "url",
            "exintro": 1,
            "explaintext": 1,
            "exlimit": 3,
        },
        headers={"User-Agent": "agentflow/0.1"},
        timeout=15,
    )
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", [])
    if not pages:
        return "No matching articles."
    pages.sort(key=lambda page: page.get("index", 0))
    return "\n\n".join(
        f"{page['title']} ({page['fullurl']})\n{page.get('extract', '')[:1500]}" for page in pages
    )


@tool
def search_web(query: str) -> str:
    """Search the web for current facts, such as news, prices and opening hours.

    Use a short query. Leave out names, numbers and other private details from the documents.
    """
    key = get_settings().tavily_api_key
    # Tavily answers a limited number of searches without a key.
    access = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
    response = httpx.post(
        WEB_SEARCH_URL, json={"query": query, "max_results": 4}, headers=access, timeout=20
    )
    if response.status_code == 401:
        return "Error: the TAVILY_API_KEY in .env is wrong."
    if response.status_code in (429, 432, 433):
        return "Error: the web search limit is reached for now. Use another source."
    response.raise_for_status()
    reply = response.json()
    if "results" not in reply:
        return "Error: web search is not available right now. Use another source."
    if not reply["results"]:
        return "No matching pages."
    return "\n\n".join(
        f"{page['title']} ({page['url']})\n{page['content'][:1200]}" for page in reply["results"]
    )


@tool
def calculate(expression: str) -> str:
    """Work out an arithmetic expression, such as (1200 * 0.18) / 12."""
    return str(_evaluate(ast.parse(expression, mode="eval").body))


@tool
def todays_date() -> str:
    """Get today's date."""
    return date.today().strftime("%A, %d %B %Y")


def _evaluate(node: ast.expr) -> int | float:
    # Walking the syntax tree ourselves means input can never run as Python code.
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and (
            abs(right) > MAX_EXPONENT or abs(left) > 10**MAX_DIGITS
        ):
            raise ValueError("That power is too large to work out.")
        result = OPERATORS[type(node.op)](left, right)
        if isinstance(result, complex) or abs(result) > 10**MAX_DIGITS:
            raise ValueError("The result is not a number this tool can return.")
        return result
    raise ValueError("Only numbers and + - * / // % ** are allowed.")


def run_tool(call: dict, tools: list[BaseTool], workspace_id: str) -> str:
    """Run one tool call. Failures go back to the agent as text, so it can try something else."""
    by_name = {item.name: item for item in tools}
    if call["name"] not in by_name:
        return f"Error: there is no tool called {call['name']}."
    chosen, args = by_name[call["name"]], dict(call["args"])
    if "workspace_id" in chosen.get_input_schema().model_fields:
        # Set here and hidden from the model, so an agent can't reach another team's documents.
        args["workspace_id"] = workspace_id
    try:
        return str(chosen.invoke(args))
    except Exception as error:
        return f"Error: {error}"
