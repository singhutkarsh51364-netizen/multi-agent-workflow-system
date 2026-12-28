import httpx
import pytest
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
