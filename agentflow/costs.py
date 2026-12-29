"""Counts the tokens each run uses, and what they cost."""

from dataclasses import dataclass

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import LLMResult

from agentflow import llm, store
from agentflow.config import get_settings
from agentflow.database import Run

MILLION = 1_000_000
# Both providers charge this much more for input that they save for later calls.
SAVING = 1.25


@dataclass(frozen=True)
class Price:
    """US dollars for a million tokens."""

    input: float
    output: float
    reused: float  # input the provider still had from an earlier call
    # Some models charge more for every token once the input is longer than this.
    long_after: float = float("inf")
    long_input: float = 1
    long_output: float = 1


# From platform.claude.com/docs/en/about-claude/pricing and developers.openai.com/api/docs/pricing
# on 29 December 2026. Other models need LLM_INPUT_PRICE and LLM_OUTPUT_PRICE in .env.
PRICES = {
    "claude-fable-5-2": Price(8, 40, reused=0.2),
    "claude-opus-5-6": Price(4, 20, reused=0.2),
    "claude-opus-5-5": Price(4, 20, reused=0.2),
    "claude-sonnet-5-6": Price(2, 10, reused=0.1),
    "claude-sonnet-5-5": Price(2, 10, reused=0.1),
    "claude-haiku-5-5": Price(0.1, 0.5, 0.01, long_after=100_000, long_input=5, long_output=5),
    "gpt-6.3-astra": Price(8, 40, 0.4, long_after=272_000, long_input=2, long_output=1.5),
    "gpt-6.2-sol": Price(2, 10, 0.1, long_after=272_000, long_input=2, long_output=1.5),
    "gpt-6.1-terra": Price(1, 5, 0.05, long_after=272_000, long_input=2, long_output=1.5),
    "gpt-6-luna": Price(0.1, 0.5, 0.01, long_after=272_000, long_input=2, long_output=1.5),
}


class CostCounter(BaseCallbackHandler):
    """Adds every AI call to its run right away, so a run that fails halfway still counts."""

    raise_error = True

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def on_llm_end(self, response: LLMResult, **kwargs) -> None:
        usage = getattr(response.generations[0][0].message, "usage_metadata", None)
        if usage:
            store.add_usage(
                self.run_id, usage["input_tokens"], usage["output_tokens"], cost_of(usage)
            )


def cost_of(usage: UsageMetadata) -> float | None:
    """What one call costs in US dollars, or None when the model's price isn't known."""
    if get_settings().llm_provider == "ollama":
        return 0.0
    price = _price()
    if not price:
        return None

    details = usage.get("input_token_details") or {}
    reused = details.get("cache_read") or 0
    saved = details.get("cache_creation") or 0
    new = usage["input_tokens"] - reused - saved
    input_cost = new * price.input + reused * price.reused + saved * price.input * SAVING
    output_cost = usage["output_tokens"] * price.output
    if usage["input_tokens"] > price.long_after:
        input_cost *= price.long_input
        output_cost *= price.long_output
    return (input_cost + output_cost) / MILLION


def describe(run: Run) -> str:
    """One line about the tokens and cost, or nothing if the run hasn't used a real model."""
    if not run.ai_calls:
        return ""
    tokens = f"{run.input_tokens + run.output_tokens:,} tokens"
    calls = "1 AI call" if run.ai_calls == 1 else f"{run.ai_calls} AI calls"
    return f"{tokens} in {calls}. {_describe_cost(run.cost)}"


def _describe_cost(cost: float | None) -> str:
    if cost is None:
        return "The cost isn't known, because the app has no price for this model."
    if cost == 0:
        return "Free, because the model runs on your own computer."
    return f"About ${cost:,.2f}." if cost >= 0.01 else "Less than $0.01."


def _price() -> Price | None:
    settings = get_settings()
    if settings.llm_input_price is not None and settings.llm_output_price is not None:
        # Without a price for reused input, count it in full rather than too low.
        own = settings.llm_input_price
        return Price(own, settings.llm_output_price, reused=own)
    return PRICES.get(llm.model_name())
