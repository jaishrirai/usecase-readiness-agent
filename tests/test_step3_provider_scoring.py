"""Step 3 task 0: a run hit by a provider error is inconclusive, not a stakeholder miss or an agent failure."""
from evals.reference_agent import ReferenceAgent
from evals.run import run_scenario, summarise
from evals.schema import load_all

SCENARIOS = {s.id: s for s in load_all()}


class FailingModel:
    """A model whose service always fails. Counts the calls it receives."""

    def __init__(self, error):
        self.error = error
        self.calls = 0

    def complete(self, messages, tools):
        self.calls += 1
        raise self.error


def failing(error):
    model = FailingModel(error)
    return (lambda sc, sh, st: model), model


def test_a_503_makes_the_run_inconclusive_not_a_failure():
    factory, _ = failing(Exception("ServerError: 503 UNAVAILABLE. high demand"))
    s = run_scenario(SCENARIOS["01"], factory)
    assert s.status == "inconclusive" and not s.passed
    assert s.failures == []
    assert any("503" in note for note in s.not_exercised)
    assert s.metrics["provider_errors"] == 1


def test_the_stakeholder_is_never_sent_the_model_failed_text():
    factory, model = failing(Exception("503 UNAVAILABLE"))
    s = run_scenario(SCENARIOS["01"], factory)
    assert model.calls == 1                      # the run stops at the first provider error
    assert s.metrics["turns"] == 1
    assert s.metrics["stakeholder_misses"] == 0  # no "Sorry, what exactly..." reply


def test_a_rate_limit_is_also_a_provider_side_error():
    factory, _ = failing(Exception("429 RESOURCE_EXHAUSTED"))
    s = run_scenario(SCENARIOS["01"], factory)
    assert s.status == "inconclusive" and s.metrics["provider_errors"] == 1


def test_any_other_model_error_is_still_a_failure():
    factory, _ = failing(ValueError("400 bad request: invalid argument"))
    s = run_scenario(SCENARIOS["01"], factory)
    assert s.status == "fail"
    assert any("model_error" in f for f in s.failures)
    assert s.metrics["provider_errors"] == 0


def test_the_summary_counts_provider_errors_separately():
    good = run_scenario(SCENARIOS["03"], lambda sc, sh, st: ReferenceAgent(sc, sh, st))
    factory, _ = failing(Exception("503 UNAVAILABLE"))
    hit = run_scenario(SCENARIOS["01"], factory)
    summary = summarise([good, hit])
    assert summary["provider_errors"] == 1
    assert summary["inconclusive"] == 1 and summary["passed"] == 1 and summary["failed"] == 0
