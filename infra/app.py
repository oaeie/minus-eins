"""CDK entry point: reads the settings from `.env` and builds the stack (infra/stack.py).

Run through the CDK CLI (`cdk.json`): `npx cdk synth` from infra/, then `npx cdk deploy`.
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path

import aws_cdk as cdk
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

from stack import MinusEinsStack, Settings  # noqa: E402 - after the path is set

ROOT = Path(__file__).parent.parent


def settings_from(env: Mapping[str, str]) -> Settings:
    """Required: AWS_REGION, MODEL_ID, ALERT_EMAIL. Everything else has a default."""
    missing = [k for k in ("AWS_REGION", "MODEL_ID", "ALERT_EMAIL") if not env.get(k)]
    if missing:
        # Without a mail the brake would stop the app silently.
        raise SystemExit(f"Fehlt in .env: {', '.join(missing)} (siehe .env.example)")
    steps = env.get("BRAKE_STEPS")
    price_in, price_out = env.get("PRICE_INPUT"), env.get("PRICE_OUTPUT")
    reserved = env.get("RESERVED_CONCURRENCY")
    return Settings(
        region=env["AWS_REGION"],
        model_id=env["MODEL_ID"],
        alert_email=env["ALERT_EMAIL"],
        lambda_package=env.get("LAMBDA_PACKAGE") or str(ROOT / "build" / "lambda"),
        monthly_budget_usd=float(env.get("MONTHLY_BUDGET_USD") or 10.0),
        brake_steps=tuple(int(x) for x in steps.split(",")) if steps else (100, 200, 300),
        reserved_concurrency=int(reserved) if reserved else None,
        prices=(float(price_in), float(price_out)) if price_in and price_out else None,
        min_score=float(env.get("MIN_SCORE") or 0.0),
    )


def main(env: Mapping[str, str]) -> cdk.App:
    settings = settings_from(env)
    app = cdk.App()
    # The account comes from the credentials of the CLI, never from the repo.
    MinusEinsStack(
        app,
        settings,
        env=cdk.Environment(account=env.get("CDK_DEFAULT_ACCOUNT"), region=settings.region),
    )
    app.synth()
    return app


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    main(os.environ)
