"""ApplyGuardrail as a filter for texts that come from search, before the model reads them.

Always a fixed guardrail version: `DRAFT` changes with every edit in the console, so a test
result would no longer describe what runs.
"""

from collections.abc import Callable
from typing import Any


def screen(client: Any, guardrail_id: str, version: str) -> Callable[[str], bool]:
    if not version.isdigit():
        raise ValueError(f"Guardrail-Version muss eine feste Nummer sein, nicht {version!r}")

    def allowed(text: str) -> bool:
        response = client.apply_guardrail(
            guardrailIdentifier=guardrail_id,
            guardrailVersion=version,
            source="INPUT",
            content=[{"text": {"text": text}}],
        )
        return response.get("action") == "NONE"

    return allowed
