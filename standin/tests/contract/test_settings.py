"""Request 1, ``GET /api/v1/settings``: every value is the configuration's (FR-084, FR-085)."""

from typing import Any

import httpx
import pytest
from PIL import Image

from tests.contract.conftest import API, OPENAPI, Backend, validate_body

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
    configured: list[str] = backend.configuration["workspace"]["accepted_formats"]
    served = settings(client)["accepted_formats"]

    assert [accepted["id"] for accepted in served] == configured
    Image.init()
    for accepted in served:
        # What the image library says of the format: nothing about a format is in code.
        label = accepted["id"].upper()
        assert accepted["label"] == label
        assert accepted["media_type"] == Image.MIME[label]
        assert accepted["extensions"] == sorted(
            extension
            for extension, known in Image.registered_extensions().items()
            if known == label
        )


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
