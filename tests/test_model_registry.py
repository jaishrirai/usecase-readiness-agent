from evals import run

CONFIRMED_ID = "gemini-3.5-flash-lite"


def test_agent_name_and_model_id_are_the_new_model():
    assert run.GEMINI_AGENT == CONFIRMED_ID
    assert run.GEMINI_MODEL_ID == CONFIRMED_ID


def test_report_label_matches_model_id():
    assert run.REAL_MODELS[run.GEMINI_AGENT] == (run.GEMINI_PROVIDER, CONFIRMED_ID)