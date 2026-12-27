"""Everything that talks to a language model goes through here."""

from typing import TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from agentflow.config import get_settings

DEFAULT_MODELS = {"anthropic": "claude-opus-5-6", "openai": "gpt-6.3-astra"}
MAX_TOKENS = 16_000
TIMEOUT_SECONDS = 180

Schema = TypeVar("Schema", bound=BaseModel)


class ModelStopped(Exception):
    """The model ended its turn without giving an answer we can use."""


def get_model() -> BaseChatModel:
    settings = get_settings()
    provider = settings.llm_provider

    if provider == "demo":
        from agentflow.demo import DemoModel

        return DemoModel()

    model = settings.llm_model or DEFAULT_MODELS[provider]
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
    """Raise if the reply was refused or cut off. Anthropic and OpenAI report these differently."""
    metadata = message.response_metadata
    incomplete = metadata.get("incomplete_details") or {}
    reason = metadata.get("stop_reason") or incomplete.get("reason")

    if message.additional_kwargs.get("refusal") or reason in ("refusal", "content_filter"):
        raise ModelStopped("The model declined to answer.")
    if reason in ("max_tokens", "max_output_tokens"):
        raise ModelStopped("The model ran out of room before it finished.")
    if reason == "schema_enforcement_failed":
        raise ModelStopped("The model could not produce a reply in the right format.")


def _require(key: str, name: str) -> str:
    if not key:
        raise RuntimeError(f"{name} is empty. Add it to .env, or set LLM_PROVIDER=demo.")
    return key
