"""Cost brake: applying it, and releasing it (both locks undone, alarms re-armed)."""

from typing import Any

import pytest

from minus_eins.backend import brake

ACCOUNT = "ACCOUNT_ID_TEST"


class Lambda:
    def __init__(self, reserved: int | None) -> None:
        self.reserved = reserved
        self.deleted: list[str] = []
        self.put: list[int] = []

    def get_function_concurrency(self, FunctionName: str) -> dict[str, Any]:  # noqa: N803
        assert FunctionName == brake.ANALYSIS_FUNCTION
        return {} if self.reserved is None else {"ReservedConcurrentExecutions": self.reserved}

    def delete_function_concurrency(self, FunctionName: str) -> None:  # noqa: N803
        self.deleted.append(FunctionName)

    def put_function_concurrency(
        self, FunctionName: str, ReservedConcurrentExecutions: int
    ) -> None:  # noqa: N803
        assert FunctionName == brake.ANALYSIS_FUNCTION
        self.put.append(ReservedConcurrentExecutions)


class Budgets:
    def __init__(self, *statuses: str, steps: tuple[int, ...] = (100, 200, 300)) -> None:
        """One status per step, lowest step first."""
        self.actions = [
            {
                "ActionId": f"a{step}",
                "Status": status,
                "ActionThreshold": {
                    "ActionThresholdValue": float(step),
                    "ActionThresholdType": "PERCENTAGE",
                },
            }
            for step, status in zip(steps, statuses, strict=False)
        ]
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


TOKENS, _, ANALYSES, _ = brake.ALARMS
ALL_OK = {name: "OK" for name in brake.ALARMS}


def test_brake_sets_reserved_concurrency_to_zero():
    calls: list[dict[str, Any]] = []

    class Lambda:
        def put_function_concurrency(self, **kwargs: Any) -> None:
            calls.append(kwargs)

    brake.apply(Lambda(), "analysis")
    assert calls == [{"FunctionName": "analysis", "ReservedConcurrentExecutions": 0}]


def run(lam: Lambda, budgets: Budgets, alarms: Alarms, reserved: int | None = None) -> list[str]:
    return brake.release(lam, budgets, alarms, ACCOUNT, reserved).lines


def test_braked_everything_is_released_and_rearmed():
    lam, budgets = Lambda(0), Budgets("EXECUTION_SUCCESS", "STANDBY", "STANDBY")
    alarms = Alarms(**{**ALL_OK, TOKENS: "ALARM"})
    lines = run(lam, budgets, alarms)
    assert lam.deleted == [brake.ANALYSIS_FUNCTION]
    assert budgets.executed == [
        {
            "AccountId": ACCOUNT,
            "BudgetName": brake.BRAKE_BUDGET,
            "ActionId": "a100",
            "ExecutionType": "REVERSE_BUDGET_ACTION",
        }
    ]
    assert alarms.set == [(TOKENS, "OK")]  # only the one in ALARM
    assert "Budget: Bedrock-Sperre aufgehoben (100 %)." in lines
    assert "Nächste Sperre bei 200 % des Budgets." in lines


def test_nothing_braked_nothing_changes():
    lam, budgets = Lambda(None), Budgets("STANDBY")
    alarms = Alarms(**{**ALL_OK, ANALYSES: "INSUFFICIENT_DATA"})
    lines = run(lam, budgets, alarms)
    assert (lam.deleted, budgets.executed, alarms.set) == ([], [], [])
    assert "Analyse: war nicht gebremst." in lines
    assert "Budget: keine Sperre aktiv." in lines


def test_a_configured_reservation_is_not_removed():
    lam = Lambda(2)
    run(lam, Budgets(), Alarms(**ALL_OK))
    assert lam.deleted == []


@pytest.mark.parametrize("status", ["PENDING", "REVERSE_SUCCESS", "EXECUTION_FAILURE", "STANDBY"])
def test_only_an_applied_budget_action_is_reversed(status):
    budgets = Budgets(status)
    run(Lambda(None), budgets, Alarms(**ALL_OK))
    assert budgets.executed == []


def test_missing_alarms_are_reported():
    lines = run(Lambda(None), Budgets(), Alarms(**{n: "OK" for n in brake.ALARMS if n != ANALYSES}))
    assert f"Alarme nicht gefunden: {ANALYSES}. Stack aktuell?" in lines


def test_spend_past_two_steps_releases_both_and_names_the_third():
    budgets = Budgets("EXECUTION_SUCCESS", "EXECUTION_SUCCESS", "STANDBY")
    lines = run(Lambda(0), budgets, Alarms(**ALL_OK))
    assert [e["ActionId"] for e in budgets.executed] == ["a100", "a200"]
    assert "Budget: Bedrock-Sperre aufgehoben (100 %, 200 %)." in lines
    assert "Nächste Sperre bei 300 % des Budgets." in lines


def test_a_step_reversed_earlier_this_month_is_not_waiting():
    """REVERSE_SUCCESS stays off until the month ends; the next waiting step counts."""
    budgets = Budgets("REVERSE_SUCCESS", "EXECUTION_SUCCESS", "STANDBY")
    lines = run(Lambda(0), budgets, Alarms(**ALL_OK))
    assert [e["ActionId"] for e in budgets.executed] == ["a200"]
    assert "Nächste Sperre bei 300 % des Budgets." in lines


def test_last_step_released_warns_that_only_the_alarms_remain():
    budgets = Budgets("REVERSE_SUCCESS", "REVERSE_SUCCESS", "EXECUTION_SUCCESS")
    lines = run(Lambda(0), budgets, Alarms(**ALL_OK))
    assert any(line.startswith("Achtung: Keine Budget-Stufe mehr scharf") for line in lines)


@pytest.mark.parametrize("status", ["EXECUTION_FAILURE", "REVERSE_FAILURE", "PENDING"])
def test_a_broken_budget_step_is_reported(status):
    """Otherwise a step that never denied anything would look like protection."""
    lines = run(Lambda(None), Budgets(status, "STANDBY"), Alarms(**ALL_OK))
    assert any(line.startswith("Achtung: Budget-Sperre fehlerhaft bei 100 %") for line in lines)
    assert status in " ".join(lines)


def test_a_configured_reservation_is_set_back_not_removed():
    lam = Lambda(0)
    lines = run(lam, Budgets(), Alarms(**ALL_OK), reserved=2)
    assert (lam.put, lam.deleted) == ([2], [])
    assert "Analyse: Bremse gelöst (Reservierung wieder 2)." in lines


def test_budget_lock_goes_before_the_concurrency():
    """Freed concurrency under a Bedrock deny would only make analyses fail."""
    order: list[str] = []
    lam, budgets = Lambda(0), Budgets("EXECUTION_SUCCESS")
    lam.delete_function_concurrency = lambda FunctionName: order.append("concurrency")  # noqa: N803
    budgets.execute_budget_action = lambda **_: order.append("budget")
    run(lam, budgets, Alarms(**ALL_OK))
    assert order == ["budget", "concurrency"]
