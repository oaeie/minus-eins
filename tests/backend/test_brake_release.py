"""Releasing the cost brake: both locks undone, alarms re-armed, nothing else touched."""

from typing import Any

import pytest

from minus_eins.backend import brake

ACCOUNT = "ACCOUNT_ID_TEST"


class Lambda:
    def __init__(self, reserved: int | None) -> None:
        self.reserved = reserved
        self.deleted: list[str] = []

    def get_function_concurrency(self, FunctionName: str) -> dict[str, Any]:  # noqa: N803
        assert FunctionName == brake.ANALYSIS_FUNCTION
        return {} if self.reserved is None else {"ReservedConcurrentExecutions": self.reserved}

    def delete_function_concurrency(self, FunctionName: str) -> None:  # noqa: N803
        self.deleted.append(FunctionName)


class Budgets:
    def __init__(self, *statuses: str) -> None:
        self.actions = [{"ActionId": f"a{i}", "Status": s} for i, s in enumerate(statuses)]
        self.executed: list[dict[str, str]] = []

    def describe_budget_actions_for_budget(self, **kwargs: str) -> dict[str, Any]:
        assert kwargs == {"AccountId": ACCOUNT, "BudgetName": brake.BRAKE_BUDGET}
        return {"Actions": self.actions}

    def execute_budget_action(self, **kwargs: str) -> None:
        self.executed.append(kwargs)


class Alarms:
    def __init__(self, **states: str) -> None:
        self.states = states
        self.set: list[tuple[str, str]] = []

    def describe_alarms(self, AlarmNames: list[str]) -> dict[str, Any]:  # noqa: N803
        assert AlarmNames == list(brake.ALARMS)
        return {
            "MetricAlarms": [
                {"AlarmName": n, "StateValue": v} for n, v in self.states.items() if n in AlarmNames
            ]
        }

    def set_alarm_state(self, AlarmName: str, StateValue: str, StateReason: str) -> None:  # noqa: N803
        self.set.append((AlarmName, StateValue))


TOKENS, ANALYSES = brake.ALARMS


def run(lam: Lambda, budgets: Budgets, alarms: Alarms) -> list[str]:
    return brake.release(lam, budgets, alarms, ACCOUNT).lines


def test_braked_everything_is_released_and_rearmed():
    lam, budgets = Lambda(0), Budgets("EXECUTION_SUCCESS")
    alarms = Alarms(**{TOKENS: "ALARM", ANALYSES: "OK"})
    lines = run(lam, budgets, alarms)
    assert lam.deleted == [brake.ANALYSIS_FUNCTION]
    assert budgets.executed == [
        {
            "AccountId": ACCOUNT,
            "BudgetName": brake.BRAKE_BUDGET,
            "ActionId": "a0",
            "ExecutionType": "REVERSE_BUDGET_ACTION",
        }
    ]
    assert alarms.set == [(TOKENS, "OK")]  # only the one in ALARM
    assert any("in diesem Monat nicht noch einmal" in line for line in lines)


def test_nothing_braked_nothing_changes():
    lam, budgets = Lambda(None), Budgets("STANDBY")
    alarms = Alarms(**{TOKENS: "OK", ANALYSES: "INSUFFICIENT_DATA"})
    lines = run(lam, budgets, alarms)
    assert (lam.deleted, budgets.executed, alarms.set) == ([], [], [])
    assert "Analyse: war nicht gebremst." in lines
    assert "Budget: keine Sperre aktiv." in lines


def test_a_configured_reservation_is_not_removed():
    lam = Lambda(2)
    run(lam, Budgets(), Alarms(**{TOKENS: "OK", ANALYSES: "OK"}))
    assert lam.deleted == []


@pytest.mark.parametrize("status", ["PENDING", "REVERSE_SUCCESS", "EXECUTION_FAILURE"])
def test_only_an_applied_budget_action_is_reversed(status):
    budgets = Budgets(status)
    run(Lambda(None), budgets, Alarms(**{TOKENS: "OK", ANALYSES: "OK"}))
    assert budgets.executed == []


def test_missing_alarms_are_reported():
    lines = run(Lambda(None), Budgets(), Alarms(**{TOKENS: "OK"}))
    assert f"Alarme nicht gefunden: {ANALYSES}. Stack aktuell?" in lines
