from evals import run


def test_haiku_agent_is_registered_with_its_exact_model_id():
    assert run.HAIKU_AGENT == "claude-haiku-5-5"
    assert run.HAIKU_AGENT in run.AGENTS
    provider, model_id = run.REAL_MODELS[run.HAIKU_AGENT]
    assert model_id == "claude-haiku-5-5"
    assert "Anthropic" in provider


def test_haiku_is_not_the_reference_agent_and_counts_as_a_real_result():
    assert run.HAIKU_AGENT not in run.NOT_AN_EVAL


def test_haiku_prices_are_set_and_not_the_free_tier_zero():
    assert run.HAIKU_PRICES["input"] > 0 and run.HAIKU_PRICES["output"] > 0


def test_gemini_registration_is_unchanged():
    assert run.GEMINI_AGENT == "gemini-3.5-flash-lite"
    assert run.GEMINI_AGENT in run.AGENTS
