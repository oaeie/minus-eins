"""The agent with Strands: the model picks the tools, the session sets the limits.

The model is passed in: `BedrockModel` in the Lambda, a scripted fake in tests. Limits hold
even if the model ignores the prompt: a hook cancels every tool call beyond MAX_TOOL_CALLS and
stops the loop after the proposal, a second hook stops it after MAX_MODEL_CALLS.
"""

from collections.abc import Callable
from typing import Any

from strands import Agent, tool
from strands.hooks import AfterToolCallEvent, BeforeModelCallEvent, BeforeToolCallEvent
from strands.models import Model
from strands.tools.executors import SequentialToolExecutor

from minus_eins.agent.prompt import SYSTEM, user_message
from minus_eins.agent.session import MAX_MODEL_CALLS, AgentSession, CollectionPoints, Outcome
from minus_eins.models import Action, DisposalRoute, Recognition, Usage
from minus_eins.rules import RuleHit

ROUTES = [r.value for r in DisposalRoute]
ACTIONS = [a.value for a in Action]


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    """Nova accepts only `type`, `properties` and `required` at the top of a tool schema."""
    return {"json": {"type": "object", "properties": properties, "required": required}}


def tools_for(session: AgentSession) -> list[Any]:
    """The session's methods as Strands tools. Descriptions are German: the model reads them."""
    text = {"type": "string"}

    @tool(
        name="find_rules",
        description="Sucht passende Einträge im Abfall-ABC der Stadt. Gibt document_id, "
        "Abfallart und Entsorgungsweg zurück.",
        inputSchema=_schema({"query": {**text, "description": "Suchbegriff"}}, ["query"]),
    )
    def find_rules(query: str) -> dict[str, Any]:
        return session.find_rules(query)

    @tool(
        name="find_collection_points",
        description="Nennt Annahmestellen mit Adresse und Öffnungszeiten für einen Weg.",
        inputSchema=_schema({"route": {"type": "string", "enum": ROUTES}}, ["route"]),
    )
    def find_collection_points(route: str) -> dict[str, Any]:
        return session.find_collection_points(route)

    @tool(
        name="ask_question",
        description="Stellt dem Nutzer genau eine kurze Rückfrage. Danach ist Schluss.",
        inputSchema=_schema({"question": text}, ["question"]),
    )
    def ask_question(question: str) -> dict[str, Any]:
        return session.ask_question(question)

    @tool(
        name="draft_listing",
        description="Entwirft eine Kleinanzeige ohne Preis. Sie wird nicht veröffentlicht.",
        inputSchema=_schema({"title": text, "text": text}, ["title", "text"]),
    )
    def draft_listing(title: str, text: str) -> dict[str, Any]:  # noqa: A002 - tool field
        return session.draft_listing(title, text)

    @tool(
        name="submit_proposal",
        description="Gibt den Vorschlag ab. Bei dispose: Weg und document_id aus find_rules.",
        inputSchema=_schema(
            {
                "action": {"type": "string", "enum": ACTIONS},
                "reasoning": {**text, "description": "Kurze Begründung auf Deutsch"},
                "disposal_route": {"type": "string", "enum": ROUTES},
                "document_id": text,
            },
            ["action", "reasoning"],
        ),
    )
    def submit_proposal(
        action: str,
        reasoning: str,
        disposal_route: str | None = None,
        document_id: str | None = None,
    ) -> dict[str, Any]:
        return session.submit_proposal(action, reasoning, disposal_route, document_id)

    return [find_rules, find_collection_points, ask_question, draft_listing, submit_proposal]


def run_agent(model: Model, session: AgentSession) -> Outcome:
    model_calls = 0

    def before_model(event: BeforeModelCallEvent) -> None:
        nonlocal model_calls
        model_calls += 1
        if model_calls > MAX_MODEL_CALLS:
            event.cancel = "Obergrenze für Modellaufrufe erreicht."

    def before_tool(event: BeforeToolCallEvent) -> None:
        if session.finished or session.exhausted:
            event.cancel_tool = "Keine weiteren Werkzeugaufrufe möglich."

    def after_tool(event: AfterToolCallEvent) -> None:
        if session.finished or session.exhausted:
            event.agent.cancel(after_current_tools=True)

    agent = Agent(
        model=model,
        tools=tools_for(session),
        system_prompt=SYSTEM,
        callback_handler=None,
        # One tool after the other: run concurrently, every hook of a batch would see the count
        # from before the batch, and all of them would pass the limit.
        tool_executor=SequentialToolExecutor(),
    )
    agent.hooks.add_callback(BeforeModelCallEvent, before_model)
    agent.hooks.add_callback(BeforeToolCallEvent, before_tool)
    agent.hooks.add_callback(AfterToolCallEvent, after_tool)
    result = agent(user_message(session.recognition))
    used = result.metrics.accumulated_usage
    usage = Usage(
        input_tokens=int(used.get("inputTokens", 0)),
        output_tokens=int(used.get("outputTokens", 0)),
        milliseconds=int(result.metrics.accumulated_metrics.get("latencyMs", 0)),
    )
    return session.outcome(usage)


def make_proposer(
    model: Model,
    search: Callable[[str], list[RuleHit]],
    points: CollectionPoints,
    screen: Callable[[str], bool] | None = None,
) -> Callable[[Recognition], Outcome]:
    def propose(recognition: Recognition) -> Outcome:
        session = AgentSession(recognition=recognition, search=search, points=points)
        if screen is not None:
            session.screen = screen
        return run_agent(model, session)

    return propose
