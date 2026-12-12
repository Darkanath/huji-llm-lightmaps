"""The settings, the map and the grid (task T020; FR-009, FR-010, FR-015 to FR-017, FR-064;
data-model.md section 2).

The whole contract is checked by the stand-in's own tests run against this service
(``tests/contract/test_workspace_contract.py``). Here is what those cannot see: that the
original and the working image are files of the shared store, that a key's presence is read
from the environment, that nothing is simulated, and what happens when a part fails.
"""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

from tests.replay.clock import HandClock
from tests.replay.service import (
    API,
    FAKE_KEY,
    client_of,
    environ_with_keys,
    image_bytes,
    raw_configuration,
    replay_entries,
    settings_for,
)
from tests.replay.toolbox import FakeToolbox
from tracer.api.app import create_app, session_of
from tracer.api.routes import Deps
from tracer.fixed import BYTES_PER_MEGABYTE, CONTRACT_VERSION
from tracer.store import Store, WriteFailed
from tracer.toolbox import ToolboxUnreachable, ToolSucceeded

MAPS = f"{API}/maps"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "store")


def make_app(tmp_path: Path, store: Store, environ: dict[str, str] | None = None) -> FastAPI:
    clock = HandClock()
    entries, _ = replay_entries([], clock)
    return create_app(
        settings_for(tmp_path, entries),
        environ_with_keys() if environ is None else environ,
        entries,
        FakeToolbox(store, clock),
        clock,
        store=store,
    )


@pytest.fixture
def app(tmp_path: Path, store: Store) -> FastAPI:
    return make_app(tmp_path, store)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_of(app) as http:
        yield http


async def submit(
    http: httpx.AsyncClient, data: bytes, filename: str = "hall.png"
) -> httpx.Response:
    return await http.post(MAPS, params={"filename": filename}, content=data)


async def submitted(http: httpx.AsyncClient, width: int = 400, height: int = 300) -> str:
    response = await submit(http, image_bytes(width, height))
    assert response.status_code == 201, response.text
    map_id: str = response.json()["map_id"]
    return map_id


async def confirm(
    http: httpx.AsyncClient, map_id: str, columns: int, consent: bool = False
) -> httpx.Response:
    return await http.put(
        f"{MAPS}/{map_id}/grid", json={"columns": columns, "crop_consent": consent}
    )


def problem(response: httpx.Response, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["kind"] == kind, body
    assert body["message"]
    return body


# --- settings ---------------------------------------------------------------------------------


async def test_the_settings_are_real_and_of_the_contracts_version(
    client: httpx.AsyncClient,
) -> None:
    body = (await client.get(f"{API}/settings")).json()

    assert body["simulated"] is False
    assert body["contract_version"] == CONTRACT_VERSION


async def test_the_settings_are_those_of_the_workspace_table(client: httpx.AsyncClient) -> None:
    raw = raw_configuration()
    workspace = raw["workspace"]

    body = (await client.get(f"{API}/settings")).json()

    assert body["max_file_size_bytes"] == workspace["max_file_size_mb"] * BYTES_PER_MEGABYTE
    assert body["max_image_dimension_px"] == raw["toolbox"]["max_input_image_px"]
    assert body["max_columns"] == workspace["max_columns"]
    assert body["suggestion_count"] == workspace["exact_fit_suggestions"]
    assert [f["id"] for f in body["accepted_formats"]] == [
        f["id"] for f in workspace["accepted_formats"]
    ]
    assert {f["id"]: f["media_type"] for f in body["accepted_formats"]}["png"] == "image/png"
    assert [(p["id"], [m["id"] for m in p["models"]]) for p in body["providers"]] == [
        (p["id"], [m["id"] for m in p["models"]]) for p in workspace["providers"]
    ]


@pytest.mark.parametrize(
    ("value", "present"),
    [(FAKE_KEY, True), ("", False), ("   ", False), (None, False)],
    ids=["set", "empty", "only spaces", "not set"],
)
async def test_a_key_is_present_when_its_variable_is_set_and_not_empty(
    tmp_path: Path, store: Store, value: str | None, present: bool
) -> None:
    """FR-064: presence only; the key is not tried against the provider."""
    variable = raw_configuration()["tracer"]["providers"]["openai"]["key_variable"]
    environ = environ_with_keys("openai") | ({} if value is None else {variable: value})

    async with client_of(make_app(tmp_path, store, environ)) as http:
        response = await http.get(f"{API}/settings")

    providers = {p["id"]: p["key_present"] for p in response.json()["providers"]}
    assert providers == {"anthropic": True, "openai": present, "google": True}
    assert FAKE_KEY not in response.text


async def test_a_model_without_a_description_has_no_such_field(client: httpx.AsyncClient) -> None:
    body = (await client.get(f"{API}/settings")).json()

    for provider in body["providers"]:
        for model in provider["models"]:
            assert model.get("description", "x") is not None


# --- submit a map -----------------------------------------------------------------------------


async def test_a_submitted_map_is_held_and_its_original_is_in_the_store(
    app: FastAPI, client: httpx.AsyncClient, store: Store
) -> None:
    data = image_bytes(400, 300)

    response = await submit(client, data, "The Old Mill.png")

    assert response.status_code == 201
    details = response.json()
    assert details == {
        "map_id": details["map_id"],
        "file_name": "The Old Mill.png",
        "width_px": 400,
        "height_px": 300,
        "format": "png",
    }
    held = session_of(app).map
    assert held is not None and held.map_id == details["map_id"]
    assert store.read_image(held.original_image_id) == data


async def test_a_refused_file_is_not_stored_and_not_held(
    app: FastAPI, client: httpx.AsyncClient, store: Store
) -> None:
    problem(await submit(client, b"not an image"), 422, "not_an_image")

    assert session_of(app).map is None
    assert not (store.root / "images").exists()


async def test_a_format_that_is_not_accepted_is_refused_with_the_accepted_ones(
    client: httpx.AsyncClient,
) -> None:
    body = problem(await submit(client, image_bytes(40, 30, "GIF")), 415, "format_not_accepted")

    labels = [f["label"] for f in raw_configuration()["workspace"]["accepted_formats"]]
    assert body["limit"] == {"name": "accepted_formats", "value": labels}


async def test_a_file_above_the_largest_size_is_refused_before_it_is_read(
    client: httpx.AsyncClient,
) -> None:
    limit = raw_configuration()["workspace"]["max_file_size_mb"] * BYTES_PER_MEGABYTE

    async def pieces() -> AsyncIterator[bytes]:
        for _ in range(limit // 65_536 + 2):
            yield bytes(65_536)

    declared = await submit(client, bytes(limit + 1))
    undeclared = await client.post(MAPS, params={"filename": "hall.png"}, content=pieces())

    for response in (declared, undeclared):
        body = problem(response, 413, "file_too_large")
        assert body["limit"] == {"name": "max_file_size_bytes", "value": limit}


async def test_an_image_above_the_largest_side_is_refused(client: httpx.AsyncClient) -> None:
    limit = raw_configuration()["toolbox"]["max_input_image_px"]

    body = problem(await submit(client, image_bytes(limit + 1, 2)), 422, "dimension_too_large")

    assert body["limit"] == {"name": "max_image_dimension_px", "value": limit}


@pytest.mark.parametrize("params", [{}, {"filename": ""}])
async def test_a_map_without_a_file_name_is_an_invalid_request(
    client: httpx.AsyncClient, params: dict[str, str]
) -> None:
    response = await client.post(MAPS, params=params, content=image_bytes(40, 30))

    problem(response, 422, "invalid_request")


async def test_a_second_map_discards_the_first_with_its_grid(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    first = await submitted(client)
    assert (await confirm(client, first, 4)).status_code == 200

    second = await submitted(client, 640, 480)

    assert second != first
    assert session_of(app).grid is None
    problem(await confirm(client, first, 4), 404, "map_not_found")


# --- confirm a grid ---------------------------------------------------------------------------


async def test_a_grid_without_a_crop_uses_the_original_as_the_working_image(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """FR-016: with no crop the working image is the original, unchanged."""
    map_id = await submitted(client, 400, 300)

    response = await confirm(client, map_id, 4)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "columns": 4,
        "rows": 3,
        "cell_size_px": 100,
        "crop_right_px": 0,
        "crop_bottom_px": 0,
        "working_width_px": 400,
        "working_height_px": 300,
        "working_image_url": None,
    }
    session = session_of(app)
    assert session.grid is not None and session.map is not None
    assert session.grid.working_image_id == session.map.original_image_id


async def test_a_grid_with_a_crop_writes_the_working_image_to_the_store(
    app: FastAPI, client: httpx.AsyncClient, store: Store
) -> None:
    # 6 columns of 66 pixels on 400 by 300: 4 rows, a crop of 4 on the right and 36 below.
    map_id = await submitted(client, 400, 300)

    response = await confirm(client, map_id, 6, consent=True)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["working_width_px"], body["working_height_px"]) == (396, 264)
    assert body["working_image_url"] == f"{MAPS}/{map_id}/working-image"
    session = session_of(app)
    assert session.grid is not None and session.map is not None
    assert session.grid.working_image_id != session.map.original_image_id
    import io

    stored = Image.open(io.BytesIO(store.read_image(session.grid.working_image_id)))
    assert stored.size == (396, 264)


async def test_the_working_image_is_always_made_from_the_original(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """FR-015: never from an earlier working image."""
    map_id = await submitted(client, 400, 300)
    await confirm(client, map_id, 6, consent=True)

    response = await confirm(client, map_id, 4)

    assert response.json()["working_width_px"] == 400
    session = session_of(app)
    assert session.grid is not None and session.map is not None
    assert session.grid.working_image_id == session.map.original_image_id


async def test_a_crop_needs_consent_and_a_refusal_keeps_the_grid_as_it_was(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    map_id = await submitted(client, 400, 300)
    await confirm(client, map_id, 4)

    problem(await confirm(client, map_id, 6, consent=False), 422, "crop_consent_required")

    held = session_of(app).grid
    assert held is not None and held.grid.columns == 4


async def test_the_grid_rules_refusals_carry_what_the_contract_says(
    client: httpx.AsyncClient,
) -> None:
    max_columns = raw_configuration()["workspace"]["max_columns"]
    map_id = await submitted(client, 1000, 800)

    out_of_range = problem(await confirm(client, map_id, 0, True), 422, "columns_out_of_range")
    too_large = problem(await confirm(client, map_id, 60, True), 422, "crop_too_large")

    assert out_of_range["limit"] == {"name": "max_columns", "value": max_columns}
    assert too_large["nearest_columns"] == 58


@pytest.mark.parametrize(
    "body",
    [{"columns": "4", "crop_consent": True}, {"columns": 4, "crop_consent": "yes"}, {"columns": 4}],
)
async def test_a_confirmation_is_read_strictly(
    client: httpx.AsyncClient, body: dict[str, object]
) -> None:
    map_id = await submitted(client)

    problem(await client.put(f"{MAPS}/{map_id}/grid", json=body), 422, "invalid_request")


async def test_the_working_image_is_served_with_its_type_and_never_kept(
    client: httpx.AsyncClient,
) -> None:
    map_id = await submitted(client, 400, 300)
    problem(await client.get(f"{MAPS}/{map_id}/working-image"), 409, "grid_not_confirmed")
    await confirm(client, map_id, 6, consent=True)

    response = await client.get(f"{MAPS}/{map_id}/working-image")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    import io

    assert Image.open(io.BytesIO(response.content)).size == (396, 264)


# --- what is not of the contract, and what fails ----------------------------------------------


async def test_an_address_the_contract_does_not_have_is_an_invalid_request(
    client: httpx.AsyncClient,
) -> None:
    problem(await client.get(f"{API}/nothing-here"), 404, "invalid_request")
    problem(await client.delete(f"{API}/settings"), 405, "invalid_request")


async def test_a_store_that_cannot_be_written_is_an_internal_error_and_says_no_more(
    tmp_path: Path, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(data: bytes) -> str:
        raise WriteFailed("could not store img-0000: Permission denied /data/secret-path")

    monkeypatch.setattr(store, "write_image", fail)
    app = make_app(tmp_path, store)

    async with client_of(app, raise_app_exceptions=False) as http:
        response = await submit(http, image_bytes(40, 30))

    body = problem(response, 500, "internal_error")
    assert "secret-path" not in response.text and "Permission" not in response.text
    assert set(body) == {"kind", "message"}
    assert session_of(app).map is None


# --- the grid proposal (T021) -----------------------------------------------------------------


def measured(cell: float, source: str = "detected") -> ToolSucceeded:
    grid = {
        "cell_size_px": cell,
        "origin_px": {"x_px": 0.0, "y_px": 0.0},
        "source": source,
        "confirmed": False,
    }
    return ToolSucceeded({"found": True, "proposals": [{"grid": grid, "confidence": 0.7}]})


def toolbox_of(app: FastAPI) -> FakeToolbox:
    deps: Deps = app.state.deps
    assert isinstance(deps.toolbox, FakeToolbox)
    return deps.toolbox


async def test_the_proposal_is_the_toolboxs_measurement_of_the_original(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    map_id = await submitted(client, 400, 300)
    toolbox_of(app).answer_next("propose_grids", measured(66.4, "estimated"))

    response = await client.get(f"{MAPS}/{map_id}/grid-proposal")

    assert response.status_code == 200
    assert response.json() == {"available": True, "source": "estimated", "columns": 6}
    held = session_of(app).map
    assert held is not None
    assert [(c.tool, c.arguments) for c in toolbox_of(app).calls] == [
        ("propose_grids", {"image_id": held.original_image_id})
    ]


async def test_a_proposal_confirms_nothing_and_calls_no_model(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    """FR-013, FR-014."""
    map_id = await submitted(client, 400, 300)
    toolbox_of(app).answer_next("propose_grids", measured(100.0))

    await client.get(f"{MAPS}/{map_id}/grid-proposal")

    assert session_of(app).grid is None
    problem(await client.get(f"{MAPS}/{map_id}/working-image"), 409, "grid_not_confirmed")


async def test_a_measurement_is_made_once_for_a_map_and_again_for_the_next(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    map_id = await submitted(client, 400, 300)
    toolbox_of(app).answer_next("propose_grids", measured(100.0))
    first = (await client.get(f"{MAPS}/{map_id}/grid-proposal")).json()
    again = (await client.get(f"{MAPS}/{map_id}/grid-proposal")).json()
    assert first == again == {"available": True, "source": "detected", "columns": 4}
    assert len(toolbox_of(app).calls) == 1
    assert session_of(app).measurement is not None

    other = await submitted(client, 640, 480)
    assert session_of(app).measurement is None
    toolbox_of(app).answer_next("propose_grids", measured(80.0))

    assert (await client.get(f"{MAPS}/{other}/grid-proposal")).json()["columns"] == 8
    assert len(toolbox_of(app).calls) == 2


async def test_a_toolbox_that_cannot_be_reached_gives_no_proposal_and_is_asked_again(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    map_id = await submitted(client, 400, 300)
    toolbox_of(app).answer_next("propose_grids", ToolboxUnreachable("propose_grids: refused"))

    response = await client.get(f"{MAPS}/{map_id}/grid-proposal")

    assert response.status_code == 200
    assert response.json() == {
        "available": False,
        "reason": "The grid could not be measured just now.",
    }
    toolbox_of(app).answer_next("propose_grids", measured(100.0))
    assert (await client.get(f"{MAPS}/{map_id}/grid-proposal")).json()["available"] is True


async def test_no_grid_found_is_said_plainly(app: FastAPI, client: httpx.AsyncClient) -> None:
    map_id = await submitted(client, 400, 300)
    toolbox_of(app).answer_next("propose_grids", ToolSucceeded({"found": False, "proposals": []}))

    body = (await client.get(f"{MAPS}/{map_id}/grid-proposal")).json()

    assert body == {"available": False, "reason": "No grid could be found on this map."}


async def test_a_proposal_for_a_map_that_is_not_held_is_not_found(
    client: httpx.AsyncClient,
) -> None:
    problem(await client.get(f"{MAPS}/nothing/grid-proposal"), 404, "map_not_found")
