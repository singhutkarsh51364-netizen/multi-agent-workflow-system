"""Everything that talks to a language model goes through here."""

from typing import TypeVar

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from agentflow.config import get_settings

DEFAULT_MODELS = {
    "ollama": "qwen3.5:4b",
    "gemini": "gemini-3.5-flash-lite",
    "anthropic": "claude-opus-5-6",
    "openai": "gpt-6.3-astra",
}
MAX_TOKENS = 16_000
TIMEOUT_SECONDS = 180

# A model on a laptop is slow, but has to answer before the app thinks the run is stuck.
LOCAL_TIMEOUT_SECONDS = 540
LOCAL_MAX_TOKENS = 2_000
# How much text the model can see at once. More needs more memory.
LOCAL_CONTEXT = 16_000

Schema = TypeVar("Schema", bound=BaseModel)


class ModelStopped(Exception):
    """The model ended its turn without giving an answer we can use."""


def model_name() -> str:
    settings = get_settings()
    return settings.llm_model or DEFAULT_MODELS[settings.llm_provider]


def get_model() -> BaseChatModel:
    settings = get_settings()
    provider = settings.llm_provider

    if provider == "demo":
        from agentflow.demo import DemoModel

        return DemoModel()

    model = model_name()
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model,
            base_url=settings.ollama_url,
            num_ctx=LOCAL_CONTEXT,
            num_predict=LOCAL_MAX_TOKENS,
            temperature=0.2,
            reasoning=False,  # thinking first takes a small model minutes per reply
            keep_alive="30m",
            client_kwargs={"timeout": LOCAL_TIMEOUT_SECONDS},
        )

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model,
            api_key=_require(settings.gemini_api_key, "GEMINI_API_KEY"),
            max_tokens=MAX_TOKENS,
            timeout=TIMEOUT_SECONDS,
            max_retries=6,  # a free key allows only a few calls a minute, so wait and try again
        )

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model,
            api_key=_require(settings.anthropic_api_key, "ANTHROPIC_API_KEY"),
            max_tokens=MAX_TOKENS,
            timeout=TIMEOUT_SECONDS,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
        )

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model,
        api_key=_require(settings.openai_api_key, "OPENAI_API_KEY"),
        max_tokens=MAX_TOKENS,
        timeout=TIMEOUT_SECONDS,
        use_responses_api=True,
    )


def ask(schema: type[Schema], messages: list[BaseMessage]) -> Schema:
    """Ask the model a question and get the answer back as `schema`."""
    structured = get_model().with_structured_output(schema, method="json_schema", include_raw=True)
    reply = structured.invoke(messages)
    check_finished(reply["raw"])
    if reply["parsed"] is None:
        raise ModelStopped(f"The model's reply did not match {schema.__name__}.")
    return reply["parsed"]


def check_finished(message: AIMessage) -> None:
    """Raise if the reply was refused or cut off. Each provider reports this differently."""
    metadata = message.response_metadata
    incomplete = metadata.get("incomplete_details") or {}
    reason = (
        metadata.get("stop_reason")
        or metadata.get("done_reason")
        or incomplete.get("reason")
        or metadata.get("normalized_finish_reason")
    )

    if message.additional_kwargs.get("refusal") or reason in ("refusal", "content_filter"):
        raise ModelStopped("The model declined to answer.")
    if reason in ("max_tokens", "max_output_tokens", "length"):
        raise ModelStopped("The model ran out of room before it finished.")
    if reason == "schema_enforcement_failed":
        raise ModelStopped("The model could not produce a reply in the right format.")


def explain(error: Exception) -> str:
    """Say what went wrong in words that help. Ollama's own messages are hard to act on."""
    settings = get_settings()
    if settings.llm_provider == "ollama":
        model = model_name()
        if isinstance(error, (httpx.ConnectError, ConnectionError)):
            return f"Ollama isn't running at {settings.ollama_url}. Open the Ollama app first."
        if isinstance(error, httpx.TimeoutException):
            return f"{model} took too long to answer. Try a smaller model in LLM_MODEL."
        if getattr(error, "status_code", None) == 404:
            return f"The model isn't on this computer yet. Run: ollama pull {model}"
    if settings.llm_provider == "gemini":
        from langchain_core.exceptions import ModelAuthenticationError, ModelRateLimitError

        if isinstance(error, ModelRateLimitError):
            return "The limit of your Gemini key is reached. Try again later, or tomorrow."
        if isinstance(error, ModelAuthenticationError) or "API_KEY_INVALID" in str(error):
            return "Google doesn't accept the GEMINI_API_KEY in .env."
    return str(error) or type(error).__name__


def _require(key: str, name: str) -> str:
    if not key:
        raise RuntimeError(f"{name} is empty. Add it to .env, or set LLM_PROVIDER=demo.")
    return key
