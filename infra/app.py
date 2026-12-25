"""CDK entry point: reads the settings from `.env` and builds the stack (infra/stack.py).

Run through the CDK CLI (`cdk.json`): `npx cdk synth` from infra/, then `npx cdk deploy`.
cdk-nag checks the stack on every synth; open findings stop it (infra/checks.py).
"""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import aws_cdk as cdk
from checks import check
from dotenv import load_dotenv
from stack import STACK_NAME, MinusEinsStack, Settings

ROOT = Path(__file__).parent.parent
REQUIRED = ("AWS_REGION", "MODEL_ID", "ALERT_EMAIL", "PRICE_INPUT", "PRICE_OUTPUT")


def settings_from(env: Mapping[str, str]) -> Settings:
    """Required: see REQUIRED. Everything else only when set; the defaults live in Settings."""
    missing = [k for k in REQUIRED if not env.get(k)]
    if missing:
        # Without a mail the brake would stop the app silently; without prices no cost alarm.
        raise SystemExit(f"Fehlt in .env: {', '.join(missing)} (siehe .env.example)")
    optional: dict[str, Any] = {}
    if steps := env.get("BRAKE_STEPS"):
        optional["brake_steps"] = tuple(int(x) for x in steps.split(","))
    if budget := env.get("MONTHLY_BUDGET_USD"):
        optional["monthly_budget_usd"] = float(budget)
    if reserved := env.get("RESERVED_CONCURRENCY"):
        optional["reserved_concurrency"] = int(reserved)
    if min_score := env.get("MIN_SCORE"):
        optional["min_score"] = float(min_score)
    return Settings(
        region=env["AWS_REGION"],
        model_id=env["MODEL_ID"],
        alert_email=env["ALERT_EMAIL"],
        prices=(float(env["PRICE_INPUT"]), float(env["PRICE_OUTPUT"])),
        lambda_package=env.get("LAMBDA_PACKAGE") or str(ROOT / "build" / "lambda"),
        **optional,
    )


def main(env: Mapping[str, str], app: cdk.App | None = None) -> cdk.App:
    settings = settings_from(env)
    app = app or cdk.App()
    # The account comes from the credentials of the CLI, never from the repo.
    stack = MinusEinsStack(
        app,
        STACK_NAME,
        settings=settings,
        env=cdk.Environment(account=env.get("CDK_DEFAULT_ACCOUNT"), region=settings.region),
    )
    check(app, stack)
    app.synth()  # raises if cdk-nag found something not acknowledged
    return app


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    main(os.environ)
