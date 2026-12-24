"""Pulumi entry point: reads the stack configuration and builds the stack (infra/stack.py)."""

import sys
from pathlib import Path

import pulumi

sys.path.insert(0, str(Path(__file__).parent))

from stack import Settings, build  # noqa: E402 - after the path is set

config = pulumi.Config("minus-eins")
aws_config = pulumi.Config("aws")
prices = config.get_object("prices")
steps = config.get_object("brakeSteps")  # e.g. [100, 200, 300], percent of the budget
build(
    Settings(
        region=aws_config.require("region"),
        model_id=config.require("modelId"),
        lambda_package=config.get("lambdaPackage") or "build/lambda",
        monthly_budget_usd=config.get_float("monthlyBudgetUsd") or 10.0,
        # Required: without a mail the brake would stop the app silently.
        # Set with: pulumi config set --secret minus-eins:alertEmail <address>
        alert_email=config.require_secret("alertEmail"),
        reserved_concurrency=config.get_int("reservedConcurrency"),
        prices=(float(prices[0]), float(prices[1])) if isinstance(prices, list) else None,
        min_score=config.get_float("minScore") or 0.0,
        brake_steps=tuple(int(x) for x in steps) if isinstance(steps, list) else (100, 200, 300),
    )
)
