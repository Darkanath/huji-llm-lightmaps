"""Requests 3 and 4 of the contract: the grid proposal, confirming a grid, the working image.

``GET /api/v1/maps/{map_id}/grid-proposal``, ``PUT /api/v1/maps/{map_id}/grid`` and
``GET /api/v1/maps/{map_id}/working-image``.

The answer of ``PUT /grid`` is compared with every case of the grid rule in
``examples/grid-cases.json``, on a real image of the case's size. A case whose
``max_columns`` is not the configured one runs on a backend configured with it.
"""

import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from tests.contract.conftest import (
    API,
    CONTRACT_DIR,
    SCENARIO_FOLDER,
    Backend,
    Document,
    StartBackend,
    read_json,
    validate_body,
    validate_problem,
)
from tests.contract.test_maps import MAPS, accepted_formats, map_details, submit

CASES: list[Document] = read_json(CONTRACT_DIR / "examples" / "grid-cases.json")["cases"]
USABLE_CASES = [case for case in CASES if "kind" not in case["expected"]]
REFUSED_CASES = [case for case in CASES if "kind" in case["expected"]]

DEFAULT_PROPOSAL: Document = read_json(SCENARIO_FOLDER / "success.json")["proposal"]
"""The proposal of the scenario the tests run by default: available, with a cell size."""


# The addresses


def proposal_address(map_id: str) -> str:
    return f"{MAPS}/{map_id}/grid-proposal"


def grid_address(map_id: str) -> str:
    return f"{MAPS}/{map_id}/grid"


def working_image_address(map_id: str) -> str:
    return f"{MAPS}/{map_id}/working-image"


# What the configuration says


def max_columns(backend: Backend) -> int:
    columns: int = backend.configuration["workspace"]["max_columns"]
    return columns


def first_format(backend: Backend) -> str:
    """The image library's name of the first accepted format."""
    name: str = accepted_formats(backend)[0]["id"].upper()
    return name


# The files


def flat_image(library_format: str, width: int, height: int) -> bytes:
    """A grey image of this size: a few kilobytes even at the largest accepted size."""
    buffer = io.BytesIO()
    Image.new("L", (width, height), 110).save(buffer, format=library_format)
    return buffer.getvalue()


def varied_image(library_format: str, width: int, height: int) -> bytes:
    """An image in which no two neighbouring pixels are alike, so a wrong crop shows."""
    pixels = bytes(
        value
        for y in range(height)
        for x in range(width)
        for value in ((x * 7) % 256, (y * 5) % 256, (x + y) % 256)
    )
    image = Image.frombytes("RGB", (width, height), pixels)
    buffer = io.BytesIO()
    image.save(buffer, format=library_format)
    return buffer.getvalue()


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


# The requests


def submit_flat(backend: Backend, http: httpx.Client, width: int, height: int) -> str:
    """Submit a grey map of this size; its id is returned."""
    details = map_details(submit(http, flat_image(first_format(backend), width, height)))
    assert (details["width_px"], details["height_px"]) == (width, height)
    map_id: str = details["map_id"]
    return map_id


def get_proposal(http: httpx.Client, map_id: str) -> Document:
    response = http.get(proposal_address(map_id))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("GridProposal", body)
    return body


def confirm(http: httpx.Client, map_id: str, columns: int, crop_consent: bool) -> httpx.Response:
    return http.put(grid_address(map_id), json={"columns": columns, "crop_consent": crop_consent})


def confirmed(response: httpx.Response) -> Document:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("ConfirmedGrid", body)
    return body


def working_image(http: httpx.Client, map_id: str) -> httpx.Response:
    response = http.get(working_image_address(map_id))
    assert response.status_code == 200, response.text
    return response


def with_proposal(
    start_backend: StartBackend, tmp_path: Path, proposal: Document, **workspace: object
) -> Backend:
    """A backend whose active scenario has this proposal."""
    scenario: dict[str, Any] = read_json(SCENARIO_FOLDER / "success.json")
    scenario["proposal"] = proposal
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / "proposing.json").write_text(json.dumps(scenario), encoding="utf-8")
    return start_backend(scenario="proposing", scenario_folder=folder, workspace=workspace or None)


def with_max_columns(start_backend: StartBackend, columns: int) -> Backend:
    """A backend whose configured maximum number of columns is this one."""
    backend = start_backend()
    if max_columns(backend) == columns:
        return backend
    return start_backend(workspace={"max_columns": columns})


# The proposal


def test_the_proposal_has_the_scenarios_source_and_columns_for_its_cell_size(
    backend: Backend, client: httpx.Client
) -> None:
    assert DEFAULT_PROPOSAL["available"] is True
    cell = DEFAULT_PROPOSAL["cell_px"]
    columns = min(12, max_columns(backend))
    map_id = submit_flat(backend, client, columns * cell, 9 * cell)

    proposal = get_proposal(client, map_id)

    assert proposal == {
        "available": True,
        "source": DEFAULT_PROPOSAL["source"],
        "columns": columns,
    }


@pytest.mark.parametrize("source", ["detected", "estimated"])
def test_the_proposals_source_is_the_scenarios(
    start_backend: StartBackend, tmp_path: Path, source: str
) -> None:
    backend = with_proposal(
        start_backend, tmp_path, {"available": True, "source": source, "cell_px": 50}
    )

    with backend.client() as http:
        proposal = get_proposal(http, submit_flat(backend, http, 500, 400))

    assert proposal == {"available": True, "source": source, "columns": 10}


@pytest.mark.parametrize(
    ("width", "height", "cell_px", "columns"),
    [
        pytest.param(2800, 2100, 70, 40, id="the width divided by the cell size"),
        pytest.param(1000, 800, 70, 14, id="14.29 is rounded down to 14, which is usable"),
        pytest.param(150, 150, 100, 2, id="1.5 is rounded up to 2"),
        pytest.param(250, 250, 100, 3, id="2.5 is rounded up to 3, not to the even 2"),
        pytest.param(40, 30, 70, 2, id="0.57 gives 1, which has no row: the nearest usable, 2"),
        pytest.param(1000, 800, 17, 58, id="58.8 gives 59, refused for its crop: the nearest, 58"),
        pytest.param(101, 101, 3, 33, id="33.7 gives 34, refused: 33 and 35 no, 33 is usable"),
    ],
)
def test_the_proposed_columns_are_derived_from_the_cell_size_and_are_usable(
    start_backend: StartBackend,
    tmp_path: Path,
    width: int,
    height: int,
    cell_px: int,
    columns: int,
) -> None:
    backend = with_proposal(
        start_backend,
        tmp_path,
        {"available": True, "source": "detected", "cell_px": cell_px},
        max_columns=60,
    )

    with backend.client() as http:
        map_id = submit_flat(backend, http, width, height)
        proposal = get_proposal(http, map_id)

        assert proposal == {"available": True, "source": "detected", "columns": columns}
        # Usable: the backend's own rule confirms it.
        assert confirmed(confirm(http, map_id, columns, True))["columns"] == columns


def test_the_proposed_columns_are_never_above_the_maximum(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    backend = with_proposal(
        start_backend, tmp_path, {"available": True, "source": "estimated", "cell_px": 10}
    )
    limit = max_columns(backend)
    width = limit * 40  # Four times as many cells of 10 pixels as there may be columns.

    with backend.client() as http:
        map_id = submit_flat(backend, http, width, width)
        proposal = get_proposal(http, map_id)

        assert proposal == {"available": True, "source": "estimated", "columns": limit}
        confirmed(confirm(http, map_id, limit, True))


def test_a_scenario_without_a_proposal_says_none_is_available_with_its_reason(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    reason = "The map shows nothing a grid could be read from."
    backend = with_proposal(start_backend, tmp_path, {"available": False, "reason": reason})

    with backend.client() as http:
        proposal = get_proposal(http, submit_flat(backend, http, 500, 400))

    assert proposal == {"available": False, "reason": reason}


def test_a_map_no_number_of_columns_fits_has_no_proposal(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    """7 by 1 with at most 5 columns: the case of ``grid-cases.json`` with nothing usable."""
    backend = with_proposal(
        start_backend,
        tmp_path,
        {"available": True, "source": "detected", "cell_px": 2},
        max_columns=5,
    )

    with backend.client() as http:
        proposal = get_proposal(http, submit_flat(backend, http, 7, 1))

    assert proposal["available"] is False
    assert proposal["reason"]


def test_a_proposal_is_not_a_confirmed_grid(backend: Backend, client: httpx.Client) -> None:
    """FR-030: asking for the proposal, any number of times, confirms nothing."""
    map_id = submit_flat(backend, client, 400, 300)

    assert get_proposal(client, map_id) == get_proposal(client, map_id)

    validate_problem(client.get(working_image_address(map_id)), 409, "grid_not_confirmed")


# Confirming: every case of the grid rule


@pytest.mark.parametrize("case", USABLE_CASES, ids=[case["name"] for case in USABLE_CASES])
def test_a_usable_case_is_confirmed_as_the_rule_says(
    start_backend: StartBackend, case: Document
) -> None:
    backend = with_max_columns(start_backend, case["max_columns"])
    expected = case["expected"]
    grid = {
        "columns": expected["columns"],
        "rows": expected["rows"],
        "cell_size_px": expected["cell_size_px"],
        "crop_right_px": expected["crop_right_px"],
        "crop_bottom_px": expected["crop_bottom_px"],
        "working_width_px": expected["columns"] * expected["cell_size_px"],
        "working_height_px": expected["rows"] * expected["cell_size_px"],
    }

    with backend.client() as http:
        map_id = submit_flat(backend, http, case["width"], case["height"])

        if expected["exact"]:
            # No crop: consent is not needed, and is ignored when given.
            for consent in (False, True):
                answer = confirmed(confirm(http, map_id, case["columns"], consent))
                assert answer == grid | {"working_image_url": None}, case["how"]
        else:
            problem = validate_problem(
                confirm(http, map_id, case["columns"], False), 422, "crop_consent_required"
            )
            assert "limit" not in problem
            assert "nearest_columns" not in problem
            # Refused, so nothing was confirmed.
            validate_problem(http.get(working_image_address(map_id)), 409, "grid_not_confirmed")

            answer = confirmed(confirm(http, map_id, case["columns"], True))
            assert answer == grid | {"working_image_url": answer["working_image_url"]}, case["how"]
            assert isinstance(answer["working_image_url"], str)

            served = http.get(answer["working_image_url"])
            assert served.status_code == 200, served.text
            with opened(served.content) as image:
                assert image.size == (grid["working_width_px"], grid["working_height_px"])


@pytest.mark.parametrize("case", REFUSED_CASES, ids=[case["name"] for case in REFUSED_CASES])
def test_a_refused_case_is_refused_as_the_rule_says(
    start_backend: StartBackend, case: Document
) -> None:
    backend = with_max_columns(start_backend, case["max_columns"])
    expected = case["expected"]

    with backend.client() as http:
        map_id = submit_flat(backend, http, case["width"], case["height"])

        # Consent changes nothing: the rule refuses before it is asked for.
        for consent in (False, True):
            problem = validate_problem(
                confirm(http, map_id, case["columns"], consent), 422, expected["kind"]
            )

            if expected["kind"] == "columns_out_of_range":
                assert problem["limit"] == {"name": "max_columns", "value": case["max_columns"]}
            else:
                assert "limit" not in problem
            if expected.get("nearest_columns") is None:
                assert "nearest_columns" not in problem
            else:
                assert problem["nearest_columns"] == expected["nearest_columns"], case["how"]

        validate_problem(http.get(working_image_address(map_id)), 409, "grid_not_confirmed")


def test_every_refusal_kind_of_the_rule_has_a_case() -> None:
    kinds = {case["expected"]["kind"] for case in REFUSED_CASES}

    assert kinds == {"columns_out_of_range", "cell_too_small", "no_complete_row", "crop_too_large"}
    assert any(
        case["expected"]["nearest_columns"] is None
        for case in REFUSED_CASES
        if case["expected"]["kind"] == "crop_too_large"
    )


# The crop and the working image


def test_the_working_image_is_the_original_cropped_at_the_right_and_bottom(
    backend: Backend, client: httpx.Client
) -> None:
    """101 by 101 with 20 columns: cells of 5, one pixel off the right and the bottom."""
    for accepted in accepted_formats(backend):
        library_format = accepted["id"].upper()
        original = varied_image(library_format, 101, 101)
        map_id = map_details(submit(client, original))["map_id"]

        grid = confirmed(confirm(client, map_id, 20, True))

        assert (grid["crop_right_px"], grid["crop_bottom_px"]) == (1, 1)
        assert grid["working_image_url"] == working_image_address(map_id)
        served = working_image(client, map_id)
        assert served.headers["content-type"] == Image.MIME[library_format]
        with opened(served.content) as image:
            assert (image.format or "").lower() == accepted["id"]  # The map's own format.
            assert image.size == (100, 100)
            if library_format == "PNG":  # Stored exactly, so the pixels can be compared.
                with opened(original) as whole:
                    kept = whole.crop((0, 0, 100, 100))
                    assert image.convert("RGB").tobytes() == kept.convert("RGB").tobytes()


def test_the_working_image_is_never_kept_by_whoever_fetched_it(
    backend: Backend, client: httpx.Client
) -> None:
    """Its address is the same for every confirmation of a map, so no copy may be reused."""
    map_id = submit_flat(backend, client, 101, 101)
    confirmed(confirm(client, map_id, 20, True))

    assert working_image(client, map_id).headers["cache-control"] == "no-store"


def test_a_second_confirmation_is_calculated_from_the_original(
    backend: Backend, client: httpx.Client
) -> None:
    """FR-027 and step 7 of the rule, with 2000 by 1500: 30 columns crop it to 1980 by 1452.

    From the original, 40 columns then fill the image exactly with cells of 50. From the
    cropped image they would give cells of 49 and another crop.
    """
    original = flat_image(first_format(backend), 2000, 1500)
    map_id = map_details(submit(client, original))["map_id"]

    cropped = confirmed(confirm(client, map_id, 30, True))
    assert (cropped["working_width_px"], cropped["working_height_px"]) == (1980, 1452)
    with opened(working_image(client, map_id).content) as image:
        assert image.size == (1980, 1452)

    exact = confirmed(confirm(client, map_id, 40, False))
    assert exact == {
        "columns": 40,
        "rows": 30,
        "cell_size_px": 50,
        "crop_right_px": 0,
        "crop_bottom_px": 0,
        "working_width_px": 2000,
        "working_height_px": 1500,
        "working_image_url": None,
    }
    # Without a crop the working image is the original, which the crop before left untouched.
    assert working_image(client, map_id).content == original

    again = confirmed(confirm(client, map_id, 30, True))
    assert again == cropped
    with opened(working_image(client, map_id).content) as image:
        assert image.size == (1980, 1452)

    # A crop after a crop: 41 columns of 48 from the original 2000, not from 1980.
    other = confirmed(confirm(client, map_id, 41, True))
    assert (other["cell_size_px"], other["crop_right_px"], other["crop_bottom_px"]) == (48, 32, 12)
    with opened(working_image(client, map_id).content) as image:
        assert image.size == (1968, 1488)


def test_a_refusal_leaves_the_confirmed_grid_as_it_was(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = submit_flat(backend, client, 1000, 800)
    confirmed(confirm(client, map_id, 58, True))

    validate_problem(confirm(client, map_id, 0, True), 422, "columns_out_of_range")
    validate_problem(confirm(client, map_id, 30, False), 422, "crop_consent_required")

    with opened(working_image(client, map_id).content) as image:
        assert image.size == (58 * 17, 47 * 17)


def test_a_map_without_a_confirmed_grid_has_no_working_image(
    backend: Backend, client: httpx.Client
) -> None:
    map_id = submit_flat(backend, client, 400, 300)

    problem = validate_problem(client.get(working_image_address(map_id)), 409, "grid_not_confirmed")

    assert "limit" not in problem


# What confirming and submitting discard (CR-004)


def test_a_new_map_discards_the_grid_of_the_map_before_it(
    backend: Backend, client: httpx.Client
) -> None:
    first = submit_flat(backend, client, 101, 101)
    confirmed(confirm(client, first, 20, True))

    second = submit_flat(backend, client, 101, 101)

    validate_problem(client.get(working_image_address(first)), 404, "map_not_found")
    validate_problem(confirm(client, first, 20, True), 404, "map_not_found")
    validate_problem(client.get(working_image_address(second)), 409, "grid_not_confirmed")


def test_confirming_a_grid_discards_the_trace(backend: Backend, client: httpx.Client) -> None:
    """CR-004, as the contract shows it: the trace's id is no longer found."""
    map_id = submit_flat(backend, client, 400, 300)
    confirmed(confirm(client, map_id, 4, False))
    model_id = backend.configuration["workspace"]["providers"][0]["models"][0]["id"]
    started = client.post(f"{API}/traces", json={"map_id": map_id, "model_id": model_id})
    assert started.status_code == 201, started.text
    trace: Document = started.json()

    confirmed(confirm(client, map_id, 4, False))

    validate_problem(client.get(trace["events_url"]), 404, "trace_not_found")


@pytest.mark.xfail(
    strict=True,
    reason="the cancel route arrives in T095. Remove this mark then. Until then the discarded "
    "trace is seen through its stream, in the test above",
)
def test_a_trace_discarded_by_a_new_grid_cannot_be_cancelled(
    backend: Backend, client: httpx.Client
) -> None:
    """CR-004 again, through request 6: the trace's id is no longer found there either."""
    map_id = submit_flat(backend, client, 400, 300)
    confirmed(confirm(client, map_id, 4, False))
    model_id = backend.configuration["workspace"]["providers"][0]["models"][0]["id"]
    started = client.post(f"{API}/traces", json={"map_id": map_id, "model_id": model_id})
    assert started.status_code == 201, started.text
    trace: Document = started.json()

    confirmed(confirm(client, map_id, 4, False))

    validate_problem(
        client.post(f"{API}/traces/{trace['trace_id']}/cancel"), 404, "trace_not_found"
    )


# An unknown map


def test_an_unknown_map_is_not_found(backend: Backend, client: httpx.Client) -> None:
    submit_flat(backend, client, 400, 300)  # A map is held, but it is not the one asked for.

    for response in (
        client.get(proposal_address("no-such-map")),
        confirm(client, "no-such-map", 4, True),
        client.get(working_image_address("no-such-map")),
    ):
        problem = validate_problem(response, 404, "map_not_found")
        assert "limit" not in problem


def test_before_any_map_is_submitted_no_map_is_found(client: httpx.Client) -> None:
    validate_problem(client.get(proposal_address("first")), 404, "map_not_found")
    validate_problem(confirm(client, "first", 4, True), 404, "map_not_found")
    validate_problem(client.get(working_image_address("first")), 404, "map_not_found")


# A body that is not a GridConfirmation


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b'{"crop_consent": true}', id="no columns"),
        pytest.param(b'{"columns": 4}', id="no consent"),
        pytest.param(b'{"columns": "4", "crop_consent": true}', id="columns as text"),
        pytest.param(b'{"columns": 4.5, "crop_consent": true}', id="columns not whole"),
        pytest.param(b'{"columns": null, "crop_consent": true}', id="columns null"),
        pytest.param(b'{"columns": true, "crop_consent": true}', id="columns a boolean"),
        pytest.param(b'{"columns": 4, "crop_consent": "true"}', id="consent as text"),
        pytest.param(b'{"columns": 4, "crop_consent": 1}', id="consent as a number"),
        pytest.param(b'{"columns": 4, "crop_consent": null}', id="consent null"),
        pytest.param(b"[4, true]", id="a list"),
        pytest.param(b"null", id="null"),
        pytest.param(b'{"columns": 4, "crop_consent": tr', id="cut short"),
        pytest.param(b"", id="empty"),
    ],
)
def test_a_body_that_is_not_a_grid_confirmation_is_an_invalid_request(
    backend: Backend, client: httpx.Client, content: bytes
) -> None:
    map_id = submit_flat(backend, client, 400, 300)

    response = client.put(
        grid_address(map_id), content=content, headers={"content-type": "application/json"}
    )

    validate_problem(response, 422, "invalid_request")
    validate_problem(client.get(working_image_address(map_id)), 409, "grid_not_confirmed")
