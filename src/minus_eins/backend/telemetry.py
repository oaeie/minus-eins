"""Log lines for CloudWatch: duration, tokens, cost and error per analysis, nothing personal.

Written in the Embedded Metric Format, so CloudWatch turns them into metrics without an API
call. Never in a log line: photos, item names, descriptions, model answers or the caller's id.
Only the fields below exist, so nothing else can slip in.
"""

import json
import sys
import time
from typing import TextIO

NAMESPACE = "MinusEins"
# Value of the "Function" dimension; the cost alarm in infra/stack.py filters on it.
ANALYSIS = "analysis"


def analysis_finished(
    *,
    function: str,
    outcome: str,
    milliseconds: int,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float | None = None,
    rule: str | None = None,
    error_code: str | None = None,
    out: TextIO | None = None,
) -> dict[str, object]:
    metrics: list[dict[str, str]] = [
        {"Name": "AnalysisMs", "Unit": "Milliseconds"},
        {"Name": "InputTokens", "Unit": "Count"},
        {"Name": "OutputTokens", "Unit": "Count"},
        {"Name": "Analyses", "Unit": "Count"},
    ]
    line: dict[str, object] = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    # Per outcome for the dashboard, per function alone for the cost alarm.
                    "Dimensions": [["Function", "Outcome"], ["Function"]],
                    "Metrics": metrics,
                }
            ],
        },
        "Function": function,
        "Outcome": outcome,
        "AnalysisMs": milliseconds,
        "InputTokens": input_tokens,
        "OutputTokens": output_tokens,
        "Analyses": 1,
    }
    if cost_usd is not None:
        metrics.append({"Name": "CostUsd", "Unit": "None"})
        line["CostUsd"] = round(cost_usd, 6)
    if rule:
        line["rule"] = rule
    if error_code:
        line["error_code"] = error_code
    print(json.dumps(line, separators=(",", ":")), file=out or sys.stdout, flush=True)
    return line
