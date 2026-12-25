"""The wiring of the Lambda entry points, with fake clients."""

import json
from typing import Any

import pytest

from minus_eins.backend import entry

ENV = {
    "AWS_REGION": "eu-central-1",
    "MODEL_ID": "eu.amazon.nova-2-lite-v1:0",
    "TABLE_NAME": "analyses",
    "PHOTO_BUCKET": "fotos",
    "ANALYSIS_FUNCTION": "analysis",
    "KNOWLEDGE_BASE_ID": "KB12345678",
    "GUIDE_PATH": "/var/task/data/waste-guide.csv",
    "POINTS_PATH": "/var/task/data/collection-points.csv",
}


class Clients:
    def __init__(self) -> None:
        self.made: list[tuple[str, dict[str, Any]]] = []
        self.invoked: list[dict[str, Any]] = []

    def __call__(self, service: str, **kwargs: Any) -> Any:
        self.made.append((service, kwargs))
        clients = self

        class Client:
            def invoke(self, **request: Any) -> None:
                clients.invoked.append(request)

        return Client()


def test_api_starts_the_analysis_asynchronously_with_owner_and_id():
    clients = Clients()
    api = entry.build_api(ENV, clients)
    api.start_analysis("owner-1", "a" * 32)
    request = clients.invoked[0]
    assert (request["FunctionName"], request["InvocationType"]) == ("analysis", "Event")
    assert json.loads(request["Payload"]) == {"owner": "owner-1", "id": "a" * 32}
    assert {kwargs["region_name"] for _, kwargs in clients.made} == {"eu-central-1"}


@pytest.mark.parametrize("missing", ["TABLE_NAME", "PHOTO_BUCKET", "ANALYSIS_FUNCTION"])
def test_api_without_its_settings_does_not_start(missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(RuntimeError, match=missing):
        entry.build_api(env, Clients())


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MODEL_ID", "global.amazon.nova-2-lite-v1:0"),
        ("MODEL_ID", "us.amazon.nova-2-lite-v1:0"),
        ("AWS_REGION", "us-east-1"),
    ],
)
def test_data_stays_in_the_eu(tmp_path, name, value):
    points = tmp_path / "p.csv"
    points.write_text("name;route;address;opening_hours;as_of\n", encoding="utf-8")
    env = {**ENV, "POINTS_PATH": str(points), name: value}
    with pytest.raises(RuntimeError, match="EU"):
        entry.build_worker(env, Clients(), lambda **_: None)


def test_worker_model_runs_with_temperature_zero_and_bedrock_timeouts(tmp_path):
    points = tmp_path / "p.csv"
    points.write_text("name;route;address;opening_hours;as_of\n", encoding="utf-8")
    made: dict[str, Any] = {}

    def model(**kwargs: Any) -> object:
        made.update(kwargs)
        return object()

    entry.build_worker({**ENV, "POINTS_PATH": str(points)}, Clients(), model)
    assert made["temperature"] == 0
    assert made["model_id"].startswith("eu.")
    assert made["boto_client_config"].read_timeout == entry.BEDROCK_READ_TIMEOUT_S


def test_guardrail_without_fixed_version_does_not_start(tmp_path):
    points = tmp_path / "p.csv"
    points.write_text("name;route;address;opening_hours;as_of\n", encoding="utf-8")
    env = {**ENV, "POINTS_PATH": str(points), "GUARDRAIL_ID": "g1", "GUARDRAIL_VERSION": "DRAFT"}
    with pytest.raises(ValueError, match="feste Nummer"):
        entry.build_worker(env, Clients(), lambda **_: None)


def test_outdated_guide_becomes_guide_outdated(tmp_path):
    from minus_eins.backend.worker import GuideOutdated

    guide = tmp_path / "g.csv"
    guide.write_text("waste_type;disposal;as_of\nLaub;Biotonne;2020-01-01\n", encoding="utf-8")
    with pytest.raises(GuideOutdated):
        entry._guide(guide)()
