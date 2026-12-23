"""All tests run without AWS: `FakeClient` replaces Bedrock."""

import pytest

from minus_eins.models import Category, Recognition
from minus_eins.recognize import SCHEMA, SYSTEM, TOOL_NAME, RecognitionFailed, recognize

TOASTER = {
    "item": "Toaster",
    "category": "electrical_device",
    "condition": "used",
    "has_battery": False,
    "confidence": "high",
}


class FakeClient:
    """Returns prepared answers in order and remembers the calls."""

    def __init__(self, *contents: list[dict]):
        self.contents = list(contents)
        self.calls: list[dict] = []

    def converse(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        return {
            "output": {"message": {"role": "assistant", "content": self.contents.pop(0)}},
            "usage": {"inputTokens": 100, "outputTokens": 20},
            "metrics": {"latencyMs": 500},
        }


def tool(tool_input: dict) -> list[dict]:
    return [{"toolUse": {"toolUseId": "1", "name": TOOL_NAME, "input": tool_input}}]


def test_valid_answer():
    client = FakeClient(tool(TOASTER))
    recognition, usage = recognize(client, "model", b"jpeg")
    assert recognition.item == "Toaster"
    assert recognition.category == Category.ELECTRICAL_DEVICE
    assert usage.input_tokens == 100
    assert len(client.calls) == 1


def test_invalid_answer_is_retried_once():
    client = FakeClient(tool(TOASTER | {"category": "toaster"}), tool(TOASTER))
    _, usage = recognize(client, "model", b"jpeg")
    assert usage.input_tokens == 200  # both calls cost
    second_question = client.calls[1]["messages"][0]["content"][1]["text"]
    assert "ungültig" in second_question


def test_gives_up_after_two_attempts():
    client = FakeClient([{"text": "Ein Toaster."}], [{"text": "Immer noch ein Toaster."}])
    with pytest.raises(RecognitionFailed):
        recognize(client, "model", b"jpeg")
    assert len(client.calls) == 2


def test_schema_top_level_only_uses_what_nova_allows():
    assert set(SCHEMA) == {"type", "properties", "required"}


def test_schema_matches_data_model():
    assert set(SCHEMA["properties"]) == set(Recognition.model_fields)
    assert set(SCHEMA["required"]) == set(Recognition.model_fields)


def test_prompt_names_every_field():
    for field in Recognition.model_fields:
        assert f"- {field}:" in SYSTEM


def test_toy_with_battery_is_hazardous():
    car = Recognition.model_validate(TOASTER | {"category": "toy", "has_battery": True})
    assert car.is_hazardous
