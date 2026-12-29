import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agentflow import costs, llm, service, store
from agentflow.config import get_settings


@pytest.fixture
def use(monkeypatch):
    def change(**settings):
        for name, value in settings.items():
            monkeypatch.setenv(name.upper(), str(value))
        get_settings.cache_clear()

    return change


def usage(input_tokens, output_tokens, **details):
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "input_token_details": details,
    }


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_the_default_models_have_a_price(use, provider):
    use(llm_provider=provider)
    assert costs.cost_of(usage(1, 1)) > 0


def test_reused_and_saved_input_have_their_own_price(use):
    use(llm_provider="anthropic")  # 4 dollars in, 20 out, 0.20 reused, 5 saved
    assert costs.cost_of(usage(1_000_000, 100_000)) == pytest.approx(4 + 2)
    mixed = usage(1_000_000, 0, cache_read=500_000, cache_creation=100_000)
    assert costs.cost_of(mixed) == pytest.approx(0.4 * 4 + 0.5 * 0.2 + 0.1 * 5)


def test_long_input_costs_more(use):
    use(llm_provider="openai")
    assert costs.cost_of(usage(272_000, 0)) == pytest.approx(0.272 * 8)
    assert costs.cost_of(usage(300_000, 10_000)) == pytest.approx(0.3 * 16 + 0.01 * 60)


def test_a_model_without_a_price(use):
    use(llm_provider="openai", llm_model="something-new")
    assert costs.cost_of(usage(1_000, 1_000)) is None
    use(llm_input_price=1, llm_output_price=2)
    assert costs.cost_of(usage(1_000_000, 1_000_000)) == 3


def test_a_model_on_this_computer_is_free(use):
    use(llm_provider="ollama")
    assert costs.cost_of(usage(1_000, 1_000)) == 0


def test_one_unknown_price_makes_the_total_unknown():
    run_id = store.create_run("Goal")
    store.add_usage(run_id, 1_000, 200, 0.004)
    assert costs.describe(store.get_run(run_id)) == "1,200 tokens in 1 AI call. Less than $0.01."
    store.add_usage(run_id, 1_000, 200, 1.5)
    assert costs.describe(store.get_run(run_id)) == "2,400 tokens in 2 AI calls. About $1.50."
    store.add_usage(run_id, 1_000, 200, None)
    store.add_usage(run_id, 1_000, 200, 1.5)
    assert "4 AI calls. The cost isn't known" in costs.describe(store.get_run(run_id))


def test_calls_are_counted_even_when_the_run_fails(use, script, monkeypatch):
    """The first two calls answer, and the third breaks."""
    use(llm_provider="anthropic", anthropic_api_key="unused")
    planner = script()

    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def with_structured_output(self, schema, **kwargs):
            return planner.with_structured_output(schema)

    def replies():
        call = {"name": "Oops", "args": {}, "id": "1"}
        yield AIMessage("", tool_calls=[call], usage_metadata=usage(1_000, 100))
        yield AIMessage("Not a draft", usage_metadata=usage(2_000, 200))
        raise RuntimeError("The connection broke")

    model = Model(messages=replies())
    monkeypatch.setattr(llm, "get_model", lambda: model)
    run_id = store.create_run("Goal")
    service.execute_run(run_id)

    run = store.get_run(run_id)
    assert run.status == "failed"
    assert (run.ai_calls, run.input_tokens, run.output_tokens) == (2, 3_000, 300)
    assert run.cost == pytest.approx(3_000 * 4e-6 + 300 * 20e-6)


def test_demo_mode_shows_nothing():
    run_id = store.create_run("Goal")
    service.execute_run(run_id)
    assert costs.describe(store.get_run(run_id)) == ""
