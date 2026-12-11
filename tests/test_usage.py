from app.llm import _tokens_from_usage, estimate_usage
from app.usage import Usage


def test_usage_accumulates_and_resets(tmp_path):
    usage = Usage(tmp_path / "usage.db")

    empty = usage.snapshot()
    assert empty["today"]["total"] == 0
    assert empty["all"]["cost"] is None

    usage.record(prompt=120, completion=80, cost=0.0012)
    usage.record(prompt=30, completion=10)

    snap = usage.snapshot()
    assert snap["today"]["requests"] == 2
    assert snap["today"]["prompt"] == 150
    assert snap["today"]["completion"] == 90
    assert snap["today"]["total"] == 240
    assert snap["today"]["cost"] == 0.0012
    assert snap["all"]["total"] == 240

    usage.reset()
    assert usage.snapshot()["all"]["total"] == 0


def test_tokens_from_openrouter_usage():
    found = _tokens_from_usage(
        {"prompt_tokens": 10, "completion_tokens": 25, "cost": 0.0003}
    )
    assert found == {"prompt": 10, "completion": 25, "cost": 0.0003, "estimated": False}


def test_tokens_from_openai_responses_usage():
    found = _tokens_from_usage({"input_tokens": 7, "output_tokens": 3})
    assert found == {"prompt": 7, "completion": 3, "cost": None, "estimated": False}


def test_tokens_from_usage_ignores_empty():
    assert _tokens_from_usage(None) is None
    assert _tokens_from_usage({}) is None
    assert _tokens_from_usage({"prompt_tokens": 0, "completion_tokens": 0}) is None


def test_estimate_usage_is_marked():
    messages = [{"role": "user", "content": "a" * 40}]
    found = estimate_usage(messages, completion_chars=20)
    assert found["prompt"] == 10
    assert found["completion"] == 5
    assert found["cost"] is None
    assert found["estimated"] is True
