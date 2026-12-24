"""A Strands model that plays a script of tool calls, so the agent loop runs without Bedrock."""

import json
from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

from strands.models import Model


class ScriptedModel(Model):
    """Each turn is (tool name, input), ("parallel", [...]) or (None, text). Then it ends."""

    def __init__(self, *turns: tuple[str | None, Any]) -> None:
        self.turns = list(turns)
        self.requests: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> dict[str, Any]:
        return {}

    async def structured_output(
        self, output_model: Any, prompt: Any, system_prompt: str | None = None, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(
        self,
        messages: Any,
        tool_specs: list[Any] | None = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterable[Any]:
        self.requests.append(
            {
                "messages": json.loads(json.dumps(messages, default=str)),
                "tools": tool_specs,
                "system": system_prompt,
            }
        )
        name, value = self.turns.pop(0) if self.turns else (None, "Fertig.")
        yield {"messageStart": {"role": "assistant"}}
        if name:
            # ("parallel", [(name, input), ...]): several tool calls in one answer.
            calls = value if name == "parallel" else [(name, value)]
            for index, (tool_name, tool_input) in enumerate(calls):
                tool_id = f"t{len(self.requests)}-{index}"
                yield {
                    "contentBlockStart": {
                        "start": {"toolUse": {"toolUseId": tool_id, "name": tool_name}}
                    }
                }
                yield {
                    "contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(tool_input)}}}
                }
                yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockDelta": {"delta": {"text": value}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
        usage = {"inputTokens": 100, "outputTokens": 10, "totalTokens": 110}
        yield {"metadata": {"usage": usage, "metrics": {"latencyMs": 50}}}
