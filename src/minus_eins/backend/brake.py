"""Cost brake: sets the reserved concurrency of the analysis Lambda to 0, and releases it.

Triggered through SNS by the budget and by two CloudWatch alarms. The message itself is not
read: only AWS Budgets and CloudWatch may publish to the topic (topic policy), so any message
means "stop". A second lock needs no code of ours: at 100 % the budget itself attaches a
policy that denies Bedrock to the analysis role.

The budget has steps (default 100, 200 and 300 %). A step that was reversed stays off for the
rest of the month; the next step still waits. So a release lets through one step, not more.

Releasing is a deliberate step by a person: `minus-eins release-brake`. Nothing releases the
concurrency by itself. The Bedrock deny is detached by AWS Budgets at the start of the next
month at the latest.
"""

from dataclasses import dataclass, field
from typing import Any

ANALYSIS_FUNCTION = "minus-eins-analysis"
BRAKE_BUDGET = "minus-eins-brake"
ALARMS = ("minus-eins-tokens-per-hour", "minus-eins-analyses-per-hour")


def apply(client: Any, function_name: str) -> None:
    client.put_function_concurrency(FunctionName=function_name, ReservedConcurrentExecutions=0)
    print(f'{{"brake":"applied","function":"{function_name}"}}', flush=True)


@dataclass
class Release:
    """What `release` did, for the person who ran it."""

    lines: list[str] = field(default_factory=list)

    def say(self, line: str) -> None:
        self.lines.append(line)


def _threshold(action: dict[str, Any]) -> float:
    return float(action.get("ActionThreshold", {}).get("ActionThresholdValue", 0))


def _steps(actions: list[dict[str, Any]]) -> str:
    return ", ".join(f"{_threshold(a):g} %" for a in sorted(actions, key=_threshold))


def release(lambda_client: Any, budgets_client: Any, alarms_client: Any, account: str) -> Release:
    """Undo both locks and re-arm the alarms. Safe to run when nothing is braked."""
    done = Release()

    # 1. Concurrency: only 0 is our brake. Another value is a configured reservation.
    current = lambda_client.get_function_concurrency(FunctionName=ANALYSIS_FUNCTION)
    reserved = current.get("ReservedConcurrentExecutions")
    if reserved == 0:
        lambda_client.delete_function_concurrency(FunctionName=ANALYSIS_FUNCTION)
        done.say("Analyse: Bremse gelöst (Reserved Concurrency entfernt).")
        done.say("War eine Reservierung konfiguriert: `npx cdk deploy` setzt sie wieder.")
    elif reserved is None:
        done.say("Analyse: war nicht gebremst.")
    else:
        done.say(f"Analyse: nicht gebremst, Reservierung {reserved} bleibt.")

    # 2. Budget action: reverse only what was applied.
    actions = budgets_client.describe_budget_actions_for_budget(
        AccountId=account, BudgetName=BRAKE_BUDGET
    )["Actions"]
    applied = [a for a in actions if a["Status"] == "EXECUTION_SUCCESS"]
    for action in applied:
        budgets_client.execute_budget_action(
            AccountId=account,
            BudgetName=BRAKE_BUDGET,
            ActionId=action["ActionId"],
            ExecutionType="REVERSE_BUDGET_ACTION",
        )
    if applied:
        done.say(f"Budget: Bedrock-Sperre aufgehoben ({_steps(applied)}).")
    else:
        done.say("Budget: keine Sperre aktiv.")
    # A reversed step stays off for the rest of the month; the next one still waits.
    waiting = [a for a in actions if a["Status"] == "STANDBY"]
    if waiting:
        done.say(f"Nächste Sperre bei {_steps([min(waiting, key=_threshold)])} des Budgets.")
    else:
        done.say(
            "Achtung: Keine Budget-Stufe mehr scharf. Bis zum Monatsende schützen nur die "
            "Alarme. Budget erhöht? Dann in der Konsole „Reset“ wählen."
        )

    # 3. Alarms act only on the change to ALARM. One still in ALARM would never brake again.
    states = alarms_client.describe_alarms(AlarmNames=list(ALARMS))["MetricAlarms"]
    for alarm in states:
        if alarm["StateValue"] == "ALARM":
            alarms_client.set_alarm_state(
                AlarmName=alarm["AlarmName"],
                StateValue="OK",
                StateReason="Bremse von Hand gelöst; nächste Auswertung entscheidet neu.",
            )
            done.say(f"Alarm {alarm['AlarmName']}: wieder scharf (OK gesetzt).")
    missing = set(ALARMS) - {a["AlarmName"] for a in states}
    if missing:
        done.say(f"Alarme nicht gefunden: {', '.join(sorted(missing))}. Stack aktuell?")
    return done
