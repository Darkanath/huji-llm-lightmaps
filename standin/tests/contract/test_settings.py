"""Request 1, ``GET /api/v1/settings``: every value is the configuration's (FR-084, FR-085).

The last tests run the committed ``no-key`` scenario: what the settings say of a provider
without a key, and what starting a trace with one of its models answers.
"""

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from PIL import Image

from tests.contract.conftest import (
    API,
    OPENAPI,
    SCENARIO_FOLDER,
    Backend,
    StartBackend,
    read_json,
    read_stream,
    validate_body,
    validate_problem,
)
from tests.contract.test_traces import start, started, with_grid

NO_KEY_SCENARIO = "no-key"
"""The committed scenario in which one provider has no key (data-model.md, section 4)."""

BYTES_PER_MEGABYTE = 1_048_576
"""data-model.md, section 5: megabytes of 1,048,576 bytes."""


def settings(client: httpx.Client) -> dict[str, Any]:
    response = client.get(f"{API}/settings")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: dict[str, Any] = response.json()
    return body


def configured_models(backend: Backend) -> list[dict[str, Any]]:
    return [
        model
        for provider in backend.configuration["workspace"]["providers"]
        for model in provider["models"]
    ]


def served_models(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [model for provider in body["providers"] for model in provider["models"]]


def test_the_settings_validate(client: httpx.Client) -> None:
    validate_body("Settings", settings(client))


def test_the_contract_version_is_the_one_of_the_openapi_document(client: httpx.Client) -> None:
    assert settings(client)["contract_version"] == OPENAPI["info"]["version"]


def test_the_stand_in_says_it_is_simulated(backend: Backend, client: httpx.Client) -> None:
    if backend.application is None:
        pytest.skip("only the stand-in must report simulated: true")

    assert settings(client)["simulated"] is True


def test_every_limit_is_the_configured_one(backend: Backend, client: httpx.Client) -> None:
    workspace = backend.configuration["workspace"]
    body = settings(client)

    assert body["max_file_size_bytes"] == workspace["max_file_size_mb"] * BYTES_PER_MEGABYTE
    assert body["max_columns"] == workspace["max_columns"]
    assert body["suggestion_count"] == workspace["exact_fit_suggestions"]
    assert body["max_zoom_percent"] == workspace["max_zoom_percent"]
    assert body["default_theme"] == workspace["default_theme"]
    assert body["default_show_tool_calls"] is workspace["show_tool_calls"]
    assert body["max_image_dimension_px"] == backend.configuration["toolbox"]["max_input_image_px"]


def test_the_accepted_formats_are_the_configured_ones_in_order(
    backend: Backend, client: httpx.Client
) -> None:
    configured: list[dict[str, Any]] = backend.configuration["workspace"]["accepted_formats"]
    served = settings(client)["accepted_formats"]

    # The label and the extensions are the configured ones; nothing about a format is in code.
    assert [
        {"id": accepted["id"], "label": accepted["label"], "extensions": accepted["extensions"]}
        for accepted in served
    ] == configured
    Image.init()
    for accepted in served:
        # Only the media type is the image library's.
        assert accepted["media_type"] == Image.MIME[accepted["id"].upper()]


def test_providers_and_models_are_in_configured_order(
    backend: Backend, client: httpx.Client
) -> None:
    configured = backend.configuration["workspace"]["providers"]
    served = settings(client)["providers"]

    assert [(p["id"], p["name"]) for p in served] == [(p["id"], p["name"]) for p in configured]
    for served_provider, configured_provider in zip(served, configured, strict=True):
        assert [(m["id"], m["name"]) for m in served_provider["models"]] == [
            (m["id"], m["name"]) for m in configured_provider["models"]
        ]


def test_a_description_is_the_configured_one(backend: Backend, client: httpx.Client) -> None:
    configured = configured_models(backend)
    served = served_models(settings(client))
    described = [model for model in configured if "description" in model]
    assert described, "the configuration describes no model"

    for served_model, configured_model in zip(served, configured, strict=True):
        if "description" in configured_model:
            assert served_model["description"] == configured_model["description"]


def test_a_model_configured_without_a_description_has_none(
    backend: Backend, client: httpx.Client
) -> None:
    configured = configured_models(backend)
    served = served_models(settings(client))
    plain = [model["id"] for model in configured if "description" not in model]
    if not plain:
        pytest.skip("every configured model has a description")

    for served_model in served:
        if served_model["id"] in plain:
            # Absent: not null and not empty.
            assert "description" not in served_model


def test_every_provider_of_the_success_scenario_has_its_key(
    backend: Backend, client: httpx.Client
) -> None:
    if backend.application is None:
        pytest.skip("only the stand-in's scenario says which keys are present")

    assert [p["key_present"] for p in settings(client)["providers"]] == [True] * len(
        backend.configuration["workspace"]["providers"]
    )


def test_no_field_holds_a_key(client: httpx.Client) -> None:
    """CR-008: the settings say whether a key is present and never carry one."""
    body = settings(client)
    allowed = {
        "Settings": {
            "contract_version",
            "simulated",
            "accepted_formats",
            "max_image_dimension_px",
            "max_file_size_bytes",
            "max_columns",
            "suggestion_count",
            "max_zoom_percent",
            "default_theme",
            "default_show_tool_calls",
            "offers_segmentation",
            "providers",
        },
        "Provider": {"id", "name", "key_present", "models"},
        "Model": {"id", "name", "description"},
    }

    assert set(body) <= allowed["Settings"]
    for provider in body["providers"]:
        assert set(provider) <= allowed["Provider"]
        assert isinstance(provider["key_present"], bool)
        for model in provider["models"]:
            assert set(model) <= allowed["Model"]
    assert "api_key" not in str(body).lower()
    assert "secret" not in str(body).lower()


# The scenario with a provider without a key


@pytest.fixture
def no_key_backend(start_backend: StartBackend) -> Backend:
    return start_backend(scenario=NO_KEY_SCENARIO)


@pytest.fixture
def no_key_client(no_key_backend: Backend) -> Iterator[httpx.Client]:
    with no_key_backend.client() as http:
        yield http


def provider_without_key() -> str:
    """The id of the one provider the committed scenario file leaves without a key."""
    without_key: list[str] = read_json(SCENARIO_FOLDER / f"{NO_KEY_SCENARIO}.json")[
        "providers_without_key"
    ]
    assert len(without_key) == 1, without_key
    return without_key[0]


def models_by_key(backend: Backend) -> tuple[list[str], list[str]]:
    """The ids of the configured models: those of the provider without a key, then the rest."""
    keyless = provider_without_key()
    providers = backend.configuration["workspace"]["providers"]
    without = [m["id"] for p in providers if p["id"] == keyless for m in p["models"]]
    others = [m["id"] for p in providers if p["id"] != keyless for m in p["models"]]
    assert without, f"the configuration has no model of {keyless}"
    assert others, "every configured model is of the provider without a key"
    return without, others


def test_the_settings_of_the_no_key_scenario_validate(no_key_client: httpx.Client) -> None:
    validate_body("Settings", settings(no_key_client))


def test_only_the_provider_of_the_no_key_scenario_has_no_key(
    no_key_backend: Backend, no_key_client: httpx.Client
) -> None:
    keyless = provider_without_key()
    configured = [p["id"] for p in no_key_backend.configuration["workspace"]["providers"]]
    assert keyless in configured

    served = settings(no_key_client)["providers"]

    assert [p["id"] for p in served] == configured
    for provider in served:
        # A boolean, so that neither null nor an absent field passes for "no key".
        assert provider["key_present"] is (provider["id"] != keyless), provider["id"]
    assert [p["id"] for p in served if not p["key_present"]] == [keyless]


def test_the_models_of_a_provider_without_a_key_are_still_listed(
    no_key_backend: Backend, no_key_client: httpx.Client
) -> None:
    """The screen shows them, disabled: they are not left out of the settings."""
    keyless = provider_without_key()
    (configured,) = [
        p for p in no_key_backend.configuration["workspace"]["providers"] if p["id"] == keyless
    ]

    (served,) = [p for p in settings(no_key_client)["providers"] if p["id"] == keyless]

    assert served["name"] == configured["name"]
    assert served["models"], "the provider without a key lists no model"
    assert [(m["id"], m["name"]) for m in served["models"]] == [
        (m["id"], m["name"]) for m in configured["models"]
    ]


def test_a_start_with_each_model_of_the_provider_without_a_key_is_refused(
    no_key_backend: Backend, no_key_client: httpx.Client
) -> None:
    without, others = models_by_key(no_key_backend)
    keyless = provider_without_key()
    (name,) = [
        p["name"]
        for p in no_key_backend.configuration["workspace"]["providers"]
        if p["id"] == keyless
    ]
    map_id = with_grid(no_key_backend, no_key_client)

    for model_id in without:
        problem = validate_problem(
            start(no_key_client, map_id, model_id), 409, "provider_key_missing"
        )
        assert name in problem["message"], model_id

    # Nothing was started: the first start that is taken is not refused as trace_running.
    started(start(no_key_client, map_id, others[0]))


def test_a_start_with_each_model_of_a_provider_with_a_key_is_accepted(
    no_key_backend: Backend, no_key_client: httpx.Client
) -> None:
    _, others = models_by_key(no_key_backend)
    map_id = with_grid(no_key_backend, no_key_client)

    ids = {started(start(no_key_client, map_id, model_id))["trace_id"] for model_id in others}

    assert len(ids) == len(others), "each trace has an id of its own"


def test_a_trace_of_the_no_key_scenario_completes(
    no_key_backend: Backend, no_key_client: httpx.Client
) -> None:
    """The scenario changes who has a key and nothing of the trace."""
    _, others = models_by_key(no_key_backend)
    map_id = with_grid(no_key_backend, no_key_client)
    trace = started(start(no_key_client, map_id, others[0]))

    events = read_stream(no_key_client, trace["events_url"])

    assert events[-1].event == "completed"
    assert events[-1].data["model"]["id"] == others[0]
