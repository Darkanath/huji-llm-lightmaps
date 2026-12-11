"""The export's two pure parts, and the one answer no contract test can reach.

The contract's request is tested through HTTP in ``tests/contract/test_export.py``. A sample
file that cannot be read happens only to a broken installation, so it is built here: an
application is given a path that holds nothing, and its session is brought to a completed
trace by hand.
"""

import asyncio
from pathlib import Path

import httpx
import pytest

from standin import scenarios
from standin.app import (
    API,
    SAMPLE_FILE,
    attachment,
    create_app,
    export_file_name,
    session_of,
)
from standin.config import CONFIG_VARIABLE
from standin.contract.models import Problem
from standin.grid import UsableGrid, calculate_grid

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"
COMMITTED_FOLDER = REPOSITORY / "standin" / "scenarios"


@pytest.mark.parametrize(
    ("map_name", "expected"),
    [
        ("hall.png", "hall.dd2vtt"),
        ("hall.final.jpeg", "hall.final.dd2vtt"),
        ("hall", "hall.dd2vtt"),
        (".hall", ".hall.dd2vtt"),
        ("hall.", "hall.dd2vtt"),
        ("a", "a.dd2vtt"),
    ],
)
def test_the_name_is_the_maps_without_its_extension(map_name: str, expected: str) -> None:
    assert export_file_name(map_name) == expected


def test_a_plain_name_is_given_once_quoted() -> None:
    assert attachment("hall.dd2vtt") == 'attachment; filename="hall.dd2vtt"'


@pytest.mark.parametrize(
    ("name", "fallback", "encoded"),
    [
        ("Saal süd.dd2vtt", "Saal s_d.dd2vtt", "Saal%20s%C3%BCd.dd2vtt"),
        ('a "b".dd2vtt', "a _b_.dd2vtt", "a%20%22b%22.dd2vtt"),
        ("a\\b.dd2vtt", "a_b.dd2vtt", "a%5Cb.dd2vtt"),
        ("a\r\nb.dd2vtt", "a__b.dd2vtt", "a%0D%0Ab.dd2vtt"),
    ],
)
def test_a_name_a_header_cannot_hold_is_given_twice(name: str, fallback: str, encoded: str) -> None:
    disposition = attachment(name)

    assert disposition == f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"
    assert disposition.isascii()
    assert disposition.isprintable()


def test_the_committed_sample_is_where_the_application_looks() -> None:
    assert SAMPLE_FILE == REPOSITORY / "standin" / "fixtures" / "sample.dd2vtt"
    assert SAMPLE_FILE.is_file()


def test_a_sample_that_cannot_be_read_is_export_unavailable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """CR-009: a backend that cannot give a valid file refuses; it never gives another."""
    startup = scenarios.startup({CONFIG_VARIABLE: str(COMMITTED_CONFIG)}, COMMITTED_FOLDER)
    missing = tmp_path / "no-sample.dd2vtt"
    app = create_app(startup, sample_file=missing)
    session = session_of(app)
    held = session.submit_map(file_name="hall.png", data=b"", format="png", width=400, height=300)
    grid = calculate_grid(width=400, height=300, columns=4, max_columns=startup.config.max_columns)
    assert isinstance(grid, UsableGrid)
    session.confirm_grid(grid, cropped=None)
    trace = session.start_trace(startup.config.providers[0].models[0])
    trace.open_stream()
    trace.place("wall")
    trace.end("completed")

    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://standin") as client:
            return await client.get(f"{API}/maps/{held.map_id}/export")

    with caplog.at_level("ERROR", logger="standin.requests"):
        response = asyncio.run(send())

    assert response.status_code == 503
    assert Problem.model_validate(response.json()).kind == "export_unavailable"
    assert "content-disposition" not in response.headers
    assert str(missing) in caplog.text
