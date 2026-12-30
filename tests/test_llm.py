import httpx
import pytest
from langchain_core.exceptions import ModelAuthenticationError, ModelRateLimitError
from langchain_core.messages import AIMessage
from ollama import ResponseError

from agentflow import llm
from agentflow.config import get_settings


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "")
    get_settings.cache_clear()


def test_ollama_is_set_up_for_a_small_computer(ollama):
    model = llm.get_model()
    assert model.model == "qwen3.5:4b"
    assert model.num_ctx == llm.LOCAL_CONTEXT
    assert model.reasoning is False


@pytest.mark.parametrize(
    ("error", "help_text"),
    [
        (httpx.ConnectError("refused"), "Open the Ollama app"),
        (httpx.ReadTimeout("slow"), "smaller model"),
        (ResponseError("model not found", 404), "ollama pull qwen3.5:4b"),
        (RuntimeError("something else"), "something else"),
    ],
)
def test_ollama_errors_say_what_to_do(ollama, error, help_text):
    assert help_text in llm.explain(error)


@pytest.mark.parametrize(
    "metadata",
    [
        {"done_reason": "length"},
        {"stop_reason": "max_tokens"},
        {"incomplete_details": {"reason": "max_output_tokens"}},
    ],
)
def test_cut_off_replies_are_noticed(metadata):
    with pytest.raises(llm.ModelStopped, match="ran out of room"):
        llm.check_finished(AIMessage("Half an ans", response_metadata=metadata))


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    get_settings.cache_clear()


def test_gemini_uses_a_model_with_a_free_tier(gemini):
    assert llm.get_model().model.endswith("gemini-3.5-flash-lite")


@pytest.mark.parametrize(
    ("error", "help_text"),
    [
        (ModelRateLimitError("429"), "limit of your Gemini key"),
        (ModelAuthenticationError("401"), "GEMINI_API_KEY"),
        (RuntimeError("reason: API_KEY_INVALID"), "GEMINI_API_KEY"),
    ],
)
def test_gemini_errors_say_what_to_do(gemini, error, help_text):
    assert help_text in llm.explain(error)


@pytest.mark.parametrize(
    ("reason", "message"), [("length", "room"), ("content_filter", "declined")]
)
def test_gemini_says_why_it_stopped(reason, message):
    reply = AIMessage("Half an ans", response_metadata={"normalized_finish_reason": reason})
    with pytest.raises(llm.ModelStopped, match=message):
        llm.check_finished(reply)
