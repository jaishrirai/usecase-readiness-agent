"""Step 3 task 0: the adapter retries a provider 503 (UNAVAILABLE, high demand). Offline tests."""
import pytest

from agent_core.provider import TRANSIENT_WAIT_SECONDS, GeminiModel, is_transient


class FakeError(Exception):
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.requests.append(model)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def text_reply(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}], "usageMetadata": {}}


def no_wait(_seconds):
    return None


MESSAGES = [{"role": "user", "content": "hi"}]


def test_503_is_retried_then_succeeds():
    waits = []
    client = FakeClient([FakeError("503 UNAVAILABLE. high demand", code=503), text_reply("ok")])
    model = GeminiModel("m", client=client, sleep=waits.append, min_interval_seconds=0.0)
    assert model.complete(MESSAGES, []).text == "ok"
    assert len(client.requests) == 2
    assert waits == [TRANSIENT_WAIT_SECONDS]


def test_503_wait_grows_and_gives_up_after_two_retries():
    waits = []
    client = FakeClient([FakeError("503 UNAVAILABLE", code=503)] * 3)
    model = GeminiModel("m", client=client, sleep=waits.append, min_interval_seconds=0.0)
    with pytest.raises(FakeError):
        model.complete(MESSAGES, [])
    assert len(client.requests) == 3
    assert waits == [TRANSIENT_WAIT_SECONDS, TRANSIENT_WAIT_SECONDS * 2]


def test_a_503_text_without_a_code_is_still_recognised():
    client = FakeClient([FakeError("ServerError: 503 UNAVAILABLE"), text_reply("ok")])
    model = GeminiModel("m", client=client, sleep=no_wait, min_interval_seconds=0.0)
    assert model.complete(MESSAGES, []).text == "ok"


def test_transient_classifier():
    assert is_transient(FakeError("x", code=503))
    assert is_transient(FakeError("The model is overloaded. UNAVAILABLE"))
    assert not is_transient(FakeError("500 internal", code=500))
    assert not is_transient(FakeError("429 RESOURCE_EXHAUSTED", code=429))
    assert not is_transient(FakeError("400 bad request", code=400))
