"""Request 2 of the contract, submit a map: ``POST /api/v1/maps``.

The body is the file's bytes and the file's name is the ``filename`` query value (research.md
R7). Every limit a test compares with is read from the backend's configuration; the files are
made here, in each format the configuration accepts, by the image library.
"""

import io
import json
import struct
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from tests.contract.conftest import (
    API,
    SCENARIO_FOLDER,
    Backend,
    Document,
    StartBackend,
    read_json,
    validate_body,
    validate_problem,
)

MAPS = f"{API}/maps"
BYTES_PER_MEGABYTE = 1_048_576
CHUNK_BYTES = 65_536
PNG_END_BYTES = 12
"""The length of the last chunk of a PNG file, which holds nothing."""


# What the configuration says


def accepted_formats(backend: Backend) -> list[Document]:
    formats: list[Document] = backend.configuration["workspace"]["accepted_formats"]
    return formats


def accepted_labels(backend: Backend) -> list[str]:
    return [accepted["label"] for accepted in accepted_formats(backend)]


def max_file_size_bytes(backend: Backend) -> int:
    megabytes: int = backend.configuration["workspace"]["max_file_size_mb"]
    return megabytes * BYTES_PER_MEGABYTE


def max_dimension_px(backend: Backend) -> int:
    pixels: int = backend.configuration["toolbox"]["max_input_image_px"]
    return pixels


# The files


def image_bytes(library_format: str, width: int, height: int) -> bytes:
    """An image of this size in this format of the image library."""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (120, 110, 100)).save(buffer, format=library_format)
    return buffer.getvalue()


def accepted_image(backend: Backend, width: int = 40, height: int = 30) -> bytes:
    """An image in the first format the backend accepts."""
    return image_bytes(accepted_formats(backend)[0]["id"].upper(), width, height)


def png_of_exactly(size_bytes: int) -> bytes:
    """A valid PNG file of exactly this many bytes: a small image and one chunk that readers
    skip, placed before the chunk that ends the file."""
    image = image_bytes("PNG", 40, 30)
    name = b"paDd"  # Ancillary and private: a reader that does not know it passes over it.
    content = bytes(size_bytes - len(image) - PNG_END_BYTES)
    padding = (
        struct.pack(">I", len(content))
        + name
        + content
        + struct.pack(">I", zlib.crc32(name + content))
    )
    padded = image[:-PNG_END_BYTES] + padding + image[-PNG_END_BYTES:]
    assert len(padded) == size_bytes
    return padded


def submit(
    http: httpx.Client, data: bytes | Iterator[bytes], filename: str = "hall.png", **headers: str
) -> httpx.Response:
    return http.post(
        MAPS,
        params={"filename": filename},
        content=data,
        headers={"content-type": "application/octet-stream"} | headers,
    )


def map_details(response: httpx.Response) -> Document:
    assert response.status_code == 201, response.text
    assert response.headers["content-type"].split(";")[0] == "application/json"
    body: Document = response.json()
    validate_body("MapDetails", body)
    return body


# A map is accepted


def test_a_map_in_each_accepted_format_returns_its_details(
    backend: Backend, client: httpx.Client
) -> None:
    formats = accepted_formats(backend)
    assert formats

    for position, accepted in enumerate(formats):
        width, height = 300 + position, 200 + position
        file_name = f"hall{accepted['extensions'][0]}"
        data = image_bytes(accepted["id"].upper(), width, height)

        details = map_details(submit(client, data, file_name))

        assert details == {
            "map_id": details["map_id"],
            "file_name": file_name,
            "width_px": width,
            "height_px": height,
            "format": accepted["id"],
        }


def test_the_format_is_recognised_from_the_content_not_the_name_or_the_declared_type(
    backend: Backend, client: httpx.Client
) -> None:
    formats = accepted_formats(backend)
    if len(formats) < 2:
        pytest.skip("needs two accepted formats")
    content_of, named_as = formats[0], formats[1]
    data = image_bytes(content_of["id"].upper(), 20, 10)
    declared = Image.MIME[named_as["id"].upper()]

    response = submit(
        client, data, f"hall{named_as['extensions'][0]}", **{"content-type": declared}
    )

    assert map_details(response)["format"] == content_of["id"]


def test_any_declared_type_is_read_as_a_file(backend: Backend, client: httpx.Client) -> None:
    """The declared type is never trusted, so it is never a reason to refuse either."""
    data = accepted_image(backend)

    for declared in ("application/json", "text/plain", "multipart/form-data; boundary=x"):
        map_details(submit(client, data, **{"content-type": declared}))


@pytest.mark.parametrize(
    "file_name",
    [
        "Great hall of the keep (level 2) final.png",
        "Grande salle d'été — niveau 2.png",
        "大広間 地下二階.png",
        "зал & двор #3 100%.png",
        "  two spaces at each end  ",
        "no-extension",
        "claims.another.format.gif",
        "a/b\\c?d=e&f.png",
    ],
)
def test_the_file_name_is_returned_unchanged(
    backend: Backend, client: httpx.Client, file_name: str
) -> None:
    details = map_details(submit(client, accepted_image(backend), file_name))

    assert details["file_name"] == file_name


def test_a_second_map_is_another_map(backend: Backend, client: httpx.Client) -> None:
    first = map_details(submit(client, accepted_image(backend, 40, 30), "first.png"))
    second = map_details(submit(client, accepted_image(backend, 50, 20), "second.png"))
    again = map_details(submit(client, accepted_image(backend, 40, 30), "first.png"))

    assert second["map_id"] != first["map_id"]
    assert (second["file_name"], second["width_px"], second["height_px"]) == ("second.png", 50, 20)
    assert again["map_id"] not in (first["map_id"], second["map_id"])


@pytest.mark.xfail(
    strict=True,
    reason="a discarded map can be asked for once a request takes a map id: "
    "the grid proposal, which arrives in T069. Remove this mark then",
)
def test_a_second_map_discards_the_first(backend: Backend, client: httpx.Client) -> None:
    """CR-004, as the contract shows it: the first map's id is no longer found."""
    first = map_details(submit(client, accepted_image(backend), "first.png"))
    second = map_details(submit(client, accepted_image(backend), "second.png"))

    validate_problem(client.get(f"{MAPS}/{first['map_id']}/grid-proposal"), 404, "map_not_found")
    assert client.get(f"{MAPS}/{second['map_id']}/grid-proposal").status_code == 200


# The limits are inclusive


def test_a_file_of_exactly_the_maximum_size_is_accepted(
    backend: Backend, client: httpx.Client
) -> None:
    data = png_of_exactly(max_file_size_bytes(backend))
    if "png" not in [accepted["id"] for accepted in accepted_formats(backend)]:
        pytest.skip("the file of an exact size is a PNG file, which is not accepted here")

    details = map_details(submit(client, data))

    assert (details["width_px"], details["height_px"]) == (40, 30)


def test_a_file_one_byte_above_the_maximum_size_is_too_large(
    backend: Backend, client: httpx.Client
) -> None:
    limit = max_file_size_bytes(backend)

    problem = validate_problem(submit(client, png_of_exactly(limit + 1)), 413, "file_too_large")

    assert problem["limit"] == {"name": "max_file_size_bytes", "value": limit}


def test_a_file_too_large_is_refused_when_its_length_is_not_declared(
    backend: Backend, client: httpx.Client
) -> None:
    """Sent in pieces, with no length stated first: the bytes received are what is counted."""
    limit = max_file_size_bytes(backend)
    data = png_of_exactly(limit + 1)

    def pieces() -> Iterator[bytes]:
        for start in range(0, len(data), CHUNK_BYTES):
            yield data[start : start + CHUNK_BYTES]

    response = submit(client, pieces())

    assert "content-length" not in response.request.headers
    problem = validate_problem(response, 413, "file_too_large")
    assert problem["limit"] == {"name": "max_file_size_bytes", "value": limit}


def test_a_file_of_the_maximum_size_is_accepted_when_its_length_is_not_declared(
    backend: Backend, client: httpx.Client
) -> None:
    data = png_of_exactly(max_file_size_bytes(backend))
    if "png" not in [accepted["id"] for accepted in accepted_formats(backend)]:
        pytest.skip("the file of an exact size is a PNG file, which is not accepted here")

    def pieces() -> Iterator[bytes]:
        for start in range(0, len(data), CHUNK_BYTES):
            yield data[start : start + CHUNK_BYTES]

    map_details(submit(client, pieces()))


def test_the_longer_side_exactly_at_the_maximum_is_accepted(
    backend: Backend, client: httpx.Client
) -> None:
    limit = max_dimension_px(backend)

    wide = map_details(submit(client, accepted_image(backend, limit, 8)))
    tall = map_details(submit(client, accepted_image(backend, 8, limit)))

    assert (wide["width_px"], wide["height_px"]) == (limit, 8)
    assert (tall["width_px"], tall["height_px"]) == (8, limit)


@pytest.mark.parametrize("tall", [False, True], ids=["wide", "tall"])
def test_the_longer_side_one_pixel_above_the_maximum_is_too_large(
    backend: Backend, client: httpx.Client, tall: bool
) -> None:
    limit = max_dimension_px(backend)
    size = (8, limit + 1) if tall else (limit + 1, 8)

    problem = validate_problem(
        submit(client, accepted_image(backend, *size)), 422, "dimension_too_large"
    )

    assert problem["limit"] == {"name": "max_image_dimension_px", "value": limit}


# The other rejections


def test_a_format_that_is_not_accepted_is_refused_with_the_accepted_formats(
    backend: Backend, client: httpx.Client
) -> None:
    ids = [accepted["id"] for accepted in accepted_formats(backend)]
    library_format = next(name for name in ("GIF", "BMP", "TIFF") if name.lower() not in ids)
    # Named and declared as an accepted format: neither makes it one.
    file_name = f"hall{accepted_formats(backend)[0]['extensions'][0]}"

    problem = validate_problem(
        submit(client, image_bytes(library_format, 40, 30), file_name),
        415,
        "format_not_accepted",
    )

    assert problem["limit"] == {"name": "accepted_formats", "value": accepted_labels(backend)}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"Not an image: a text file that was named hall.png.\n", id="text"),
        pytest.param(b"", id="empty"),
        pytest.param(b"\x89PNG\r\n\x1a\n" + bytes(64), id="starts like an image"),
    ],
)
def test_a_file_that_is_no_image_is_refused(client: httpx.Client, data: bytes) -> None:
    problem = validate_problem(submit(client, data, "hall.png"), 422, "not_an_image")

    assert "limit" not in problem


def test_an_image_cut_short_is_no_image(backend: Backend, client: httpx.Client) -> None:
    whole = accepted_image(backend, 400, 300)

    validate_problem(submit(client, whole[: len(whole) // 2]), 422, "not_an_image")


def test_a_rejection_is_followed_by_an_accepted_map(backend: Backend, client: httpx.Client) -> None:
    validate_problem(submit(client, b"no image"), 422, "not_an_image")

    map_details(submit(client, accepted_image(backend)))


# The file name is required


def test_a_missing_file_name_is_an_invalid_request(backend: Backend, client: httpx.Client) -> None:
    response = client.post(MAPS, content=accepted_image(backend))

    problem = validate_problem(response, 422, "invalid_request")
    assert "filename" in problem["message"]


def test_an_empty_file_name_is_an_invalid_request(backend: Backend, client: httpx.Client) -> None:
    problem = validate_problem(submit(client, accepted_image(backend), ""), 422, "invalid_request")

    assert "filename" in problem["message"]


# The scenario's rejection comes after the real limits (FR-079)


def rejecting(start_backend: StartBackend, tmp_path: Path, kind: str) -> Backend:
    """A backend whose active scenario rejects every upload that passes the real limits."""
    scenario: dict[str, Any] = read_json(SCENARIO_FOLDER / "success.json")
    scenario["upload"] = {"reject": kind}
    folder = tmp_path / "scenarios"
    folder.mkdir()
    (folder / "rejecting.json").write_text(json.dumps(scenario), encoding="utf-8")
    return start_backend(scenario="rejecting", scenario_folder=folder)


@pytest.mark.parametrize(
    ("kind", "status", "limit_name"),
    [
        ("format_not_accepted", 415, "accepted_formats"),
        ("file_too_large", 413, "max_file_size_bytes"),
        ("dimension_too_large", 422, "max_image_dimension_px"),
        ("not_an_image", 422, None),
    ],
)
def test_a_scenario_rejects_every_upload_with_its_kind(
    start_backend: StartBackend, tmp_path: Path, kind: str, status: int, limit_name: str | None
) -> None:
    backend = rejecting(start_backend, tmp_path, kind)
    limits = {
        "accepted_formats": accepted_labels(backend),
        "max_file_size_bytes": max_file_size_bytes(backend),
        "max_image_dimension_px": max_dimension_px(backend),
    }

    with backend.client() as http:
        for accepted in accepted_formats(backend):
            data = image_bytes(accepted["id"].upper(), 40, 30)

            problem = validate_problem(submit(http, data), status, kind)

            if limit_name is None:
                assert "limit" not in problem
            else:
                assert problem["limit"] == {"name": limit_name, "value": limits[limit_name]}


def test_the_real_limits_are_applied_before_the_scenarios_rejection(
    start_backend: StartBackend, tmp_path: Path
) -> None:
    backend = rejecting(start_backend, tmp_path, "format_not_accepted")
    too_wide = accepted_image(backend, max_dimension_px(backend) + 1, 8)
    too_large = bytes(max_file_size_bytes(backend) + 1)

    with backend.client() as http:
        validate_problem(submit(http, b"a text file"), 422, "not_an_image")
        validate_problem(submit(http, too_wide), 422, "dimension_too_large")
        validate_problem(submit(http, too_large), 413, "file_too_large")
        validate_problem(submit(http, accepted_image(backend)), 415, "format_not_accepted")
        validate_problem(http.post(MAPS, content=accepted_image(backend)), 422, "invalid_request")
