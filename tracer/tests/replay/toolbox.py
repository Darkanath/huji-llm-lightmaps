"""The fake toolbox: it stands behind ``tracer.toolbox.Toolbox`` (task T018). Test code only.

It answers the eight tools offered to the model and the three the service calls itself, with
no process and no network. It shares no code with the toolbox and is held to the toolbox's
committed schemas from both sides: an input the contract forbids fails the test that sent it
(``AssertionError``, a fault of the code under test, never a tool's error), and
``tests/unit/test_fake_toolbox.py`` checks every output against the tool's output schema.

It does not trace and does not measure: pictures are plain images of the right size, candidate
segments and grid proposals are made up, merging and joining return what they were given. What
a test needs otherwise it sets with ``answer_next``; ``delay_next`` makes a call last on the
injected clock, for the tests of stopping during a toolbox call. ``calls`` keeps every call
with the time it started, for the assertion that none starts after an ending (SC-006).

Pictures and documents are written to the store the service reads, by the store's layout.
"""

import hashlib
import io
import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, cast

from jsonschema import Draft202012Validator
from PIL import Image

from tracer import fixed
from tracer.clock import Clock
from tracer.store import MissingFile, Store, StoreError
from tracer.toolbox import ToolboxError, ToolFailed, ToolOutcome, ToolSucceeded

SCHEMAS = Path(__file__).resolve().parents[3] / "toolbox" / "contracts" / "schemas"
MAX_OUTPUT_IMAGE_PX = 4096
"""The toolbox's largest output image, as its catalogue states it."""


@dataclass(frozen=True)
class Call:
    """One call the fake was given."""

    tool: str
    arguments: dict[str, Any]
    started_at: float
    """The clock's time when the call started."""


def _validator(tool: str) -> Draft202012Validator:
    return Draft202012Validator(
        json.loads((SCHEMAS / f"{tool}.input.json").read_text(encoding="utf-8"))
    )


class FakeToolbox:
    """A toolbox that answers at once, from the store and the clock it is given."""

    TOOLS: ClassVar[tuple[str, ...]] = (
        "crop_region",
        "overlay_grid",
        "overlay_geometry",
        "convert_points",
        "snap_points",
        "detect_segments",
        "merge_segments",
        "join_endpoints",
        "propose_grids",
        "assemble_uvtt",
        "validate_uvtt",
    )
    """The tools the service can call: the eight offered and its own three."""

    largest_output_px: ClassVar[int] = MAX_OUTPUT_IMAGE_PX
    """The longer side of the largest picture this toolbox returns; a larger one it refuses
    with ``output_too_large``, as the real one does."""

    def __init__(
        self, store: Store, clock: Clock, *, refuse_forbidden_inputs: bool = False
    ) -> None:
        """``refuse_forbidden_inputs``: answer an input the tool contract forbids with
        ``invalid_input``, as the real toolbox does, in place of failing the test. For the
        replay of a recorded trace, which holds the model's own mistakes (a scale below 1);
        everywhere else a forbidden input is a fault of the service and fails the test."""
        self._store = store
        self._clock = clock
        self._refuse_forbidden_inputs = refuse_forbidden_inputs
        self._validators = {tool: _validator(tool) for tool in self.TOOLS}
        self._answers: defaultdict[str, list[ToolOutcome | ToolboxError]] = defaultdict(list)
        self._delays: defaultdict[str, list[float]] = defaultdict(list)
        self.calls: list[Call] = []
        """Every call, in order, abandoned ones included."""
        self.in_flight = 0
        """How many calls are waiting on the clock now."""
        self.abandoned = 0
        """How many calls were cancelled while they waited."""
        self.closed = False

    # --- what a test sets ---------------------------------------------------------------------

    def answer_next(self, tool: str, answer: ToolOutcome | ToolboxError) -> None:
        """The next call of ``tool`` returns this outcome, or raises this error."""
        self._answers[tool].append(answer)

    def delay_next(self, tool: str, seconds: float) -> None:
        """The next call of ``tool`` lasts ``seconds`` on the clock before it answers."""
        self._delays[tool].append(seconds)

    # --- the interface ------------------------------------------------------------------------

    async def call(self, tool: str, arguments: Mapping[str, object]) -> ToolOutcome:
        """Answer one call as the toolbox would."""
        if self.closed:
            raise RuntimeError("the fake toolbox is closed")
        if tool not in self._validators:
            raise AssertionError(f"{tool} is not a tool the service may call")
        given: dict[str, Any] = json.loads(json.dumps(arguments))
        faults = [error.message for error in cast(Any, self._validators[tool]).iter_errors(given)]
        if faults and not self._refuse_forbidden_inputs:
            raise AssertionError(f"{tool} was given an input the tool contract forbids: {faults}")
        self.calls.append(Call(tool, given, self._clock.now()))
        if self._delays[tool]:
            self.in_flight += 1
            try:
                await self._clock.sleep(self._delays[tool].pop(0))
            except BaseException:
                self.abandoned += 1
                raise
            finally:
                self.in_flight -= 1
        if self._answers[tool]:
            answer = self._answers[tool].pop(0)
            if isinstance(answer, ToolboxError):
                raise answer
            return answer
        if faults:
            return ToolFailed("invalid_input", None, faults[0], None, None)
        try:
            return ToolSucceeded(getattr(self, f"_{tool}")(given))
        except _Refused as refused:
            return refused.error

    async def aclose(self) -> None:
        """Take no further call."""
        self.closed = True

    # --- the store ----------------------------------------------------------------------------

    def _size(self, image_id: str) -> tuple[int, int]:
        try:
            data = self._store.read_image(image_id)
        except MissingFile:
            raise _Refused(
                "image_not_found",
                "image_id",
                f"no image has the identifier {image_id!r}",
                None,
                "Use an identifier returned by a tool or by the upload",
            ) from None
        except StoreError:
            raise _Refused(
                "image_unreadable", "image_id", "the file is not readable", None, None
            ) from None
        with Image.open(io.BytesIO(data)) as image:
            return image.size

    def _picture(self, arguments: dict[str, Any], shade: int) -> dict[str, Any]:
        """A plain stored image of the region asked for, at the scale asked for."""
        width, height = self._size(arguments["image_id"])
        region = arguments.get("region") or {
            "x_px": 0,
            "y_px": 0,
            "width_px": width,
            "height_px": height,
        }
        if (
            region["x_px"] + region["width_px"] > width
            or region["y_px"] + region["height_px"] > height
        ):
            raise _Refused(
                "region_out_of_bounds",
                "region",
                f"the region is not inside the image, which is {width} by {height} pixels",
                f"a region within {width} by {height} pixels",
                "Use a region within the stated image size",
            )
        scale = float(arguments.get("scale", 1.0))
        out_width = max(1, round(region["width_px"] * scale))
        out_height = max(1, round(region["height_px"] * scale))
        if max(out_width, out_height) > self.largest_output_px:
            raise _Refused(
                "output_too_large",
                "scale",
                f"the enlarged image would exceed {self.largest_output_px} pixels",
                "a smaller scale or a smaller region",
                "Use the stated largest scale, or a smaller region",
            )
        data = io.BytesIO()
        painted = self._paint(arguments, region, (out_width, out_height), shade)
        painted.save(data, format="PNG", compress_level=1)
        return {
            "image_id": self._store.write_image(data.getvalue()),
            "width_px": out_width,
            "height_px": out_height,
            "region": region,
            "scale": scale,
        }

    def _paint(
        self, arguments: dict[str, Any], region: dict[str, Any], size: tuple[int, int], shade: int
    ) -> Image.Image:
        """The picture a tool returns: here a plain one of the right size. A test that needs
        the map and the items in it overrides this."""
        del arguments
        colour = (shade, int(region["x_px"]) % 256, int(region["y_px"]) % 256)
        return Image.new("RGB", size, colour)

    # --- the tools ----------------------------------------------------------------------------

    def _crop_region(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._picture(arguments, shade=40)

    def _overlay_grid(self, arguments: dict[str, Any]) -> dict[str, Any]:
        picture = self._picture(arguments, shade=120)
        cell = arguments["grid"]["cell_size_px"]
        region = picture["region"]
        lines = int(region["width_px"] // cell) + 1 + int(region["height_px"] // cell) + 1
        return picture | {"lines_drawn": lines}

    def _overlay_geometry(self, arguments: dict[str, Any]) -> dict[str, Any]:
        geometry = arguments["geometry"]
        ids = [
            item["id"] for kind in ("walls", "doors", "lights") for item in geometry.get(kind, [])
        ]
        if len(set(ids)) != len(ids):
            raise _Refused("duplicate_id", "geometry", "two items share an identifier", None, None)
        return self._picture(arguments, shade=200) | {
            "legend": {"walls": "#ff3b30", "doors": "#34c759", "lights": "#ffcc00"},
            "drawn_ids": ids,
        }

    def _convert_points(self, arguments: dict[str, Any]) -> dict[str, Any]:
        cell = arguments["grid"]["cell_size_px"]
        to_grid = arguments["from_unit"] == "px"
        points = [
            [x / cell, y / cell] if to_grid else [x * cell, y * cell]
            for x, y in arguments["points"]
        ]
        return {"unit": "grid" if to_grid else "px", "points": points}

    def _snap_points(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Each point goes to the nearest intersection, when it is within the tolerance."""
        tolerance = arguments.get("tolerance", 0.25)
        results: list[dict[str, Any]] = []
        for point in arguments["points"]:
            x, y = round(point["x"]), round(point["y"])
            distance = ((point["x"] - x) ** 2 + (point["y"] - y) ** 2) ** 0.5
            if distance <= tolerance:
                results.append(
                    {
                        "snapped": True,
                        "point": {"x": x, "y": y},
                        "target": "intersection",
                        "distance": distance,
                    }
                )
            else:
                results.append({"snapped": False, "point": point, "target": None, "distance": 0.0})
        return {"unit": "grid", "results": results}

    def _detect_segments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """One made-up candidate along the top edge of the region: a hint, as the real ones."""
        self._size(arguments["image_id"])
        cell = arguments["grid"]["cell_size_px"]
        region = arguments.get("region") or {"x_px": 0, "y_px": 0, "width_px": cell}
        a = {"x": region["x_px"] / cell, "y": region["y_px"] / cell}
        b = {"x": (region["x_px"] + region["width_px"]) / cell, "y": region["y_px"] / cell}
        candidate = {"id": "c1", "a": a, "b": b, "strength": 0.9}
        return {
            "unit": "grid",
            "candidates": [candidate],
            "chains": [],
            "truncated": False,
            "total_found": 1,
        }

    def _unchanged(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """The geometry as it was given, every item derived from itself."""
        geometry = arguments["geometry"]
        derived = [
            {"id": item["id"], "kind": kind, "sources": [item["id"]], "change": "unchanged"}
            for kind, key in (("wall", "walls"), ("door", "doors"), ("light", "lights"))
            for item in geometry.get(key, [])
        ]
        return {
            "geometry": {
                "unit": "grid",
                "walls": geometry.get("walls", []),
                "doors": [door | {"state": "closed"} for door in geometry.get("doors", [])],
                "lights": geometry.get("lights", []),
            },
            "provenance": {"derived": derived, "removed": []},
        }

    _merge_segments = _unchanged
    _join_endpoints = _unchanged

    def _propose_grids(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """A made-up measurement: drawn lines, ten cells across, from the corner."""
        width, height = self._size(arguments["image_id"])
        grid = {
            "cell_size_px": width / 10,
            "origin_px": {"x_px": 0.0, "y_px": 0.0},
            "source": "detected",
            "confirmed": False,
        }
        return {
            "found": True,
            "proposals": [{"grid": grid, "confidence": 0.9}],
            "image_width_px": width,
            "image_height_px": height,
        }

    def _assemble_uvtt(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """A document with the format's own field names, written to the store's documents."""
        width, height = self._size(arguments["image_id"])
        cell = arguments["grid"]["cell_size_px"]
        geometry = arguments["geometry"]
        size = {"x": width // cell, "y": height // cell}
        document = {
            "format": 0.3,
            "resolution": {
                "map_origin": {"x": 0, "y": 0},
                "map_size": size,
                "pixels_per_grid": cell,
            },
            "line_of_sight": [[wall["a"], wall["b"]] for wall in geometry.get("walls", [])],
            "portals": [
                {"bounds": [door["a"], door["b"]], "closed": door.get("state") != "open"}
                for door in geometry.get("doors", [])
            ],
            "lights": geometry.get("lights", []),
            "image": arguments["image_id"],
        }
        data = json.dumps(document).encode("utf-8")
        document_id = (
            fixed.DOCUMENT_ID_PREFIX + hashlib.sha256(data).hexdigest()[: fixed.ID_HEX_DIGITS]
        )
        folder = self._store.root / fixed.STORE_DOCUMENTS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{document_id}.{fixed.DOCUMENT_EXTENSION}").write_bytes(data)
        return {
            "document_id": document_id,
            "map_size_cells": size,
            "pixels_per_grid": cell,
            "walls": len(geometry.get("walls", [])),
            "doors": len(geometry.get("doors", [])),
            "lights": len(geometry.get("lights", [])),
            "grid_unconfirmed": not arguments["grid"]["confirmed"],
            "grid_source": arguments["grid"]["source"],
            "grid_confidence": None,
        }

    def _validate_uvtt(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            self._store.read_document(arguments["document_id"])
        except StoreError:
            raise _Refused(
                "document_not_found",
                "document_id",
                "no document has that identifier",
                None,
                "Use an identifier returned by assemble_uvtt",
            ) from None
        return {"valid": True, "problems": [], "grid_unconfirmed": False}


class _Refused(Exception):
    """A tool's own error, raised inside a fake tool and returned by ``call``."""

    def __init__(
        self, code: str, field: str | None, message: str, accepted: str | None, remedy: str | None
    ) -> None:
        super().__init__(code)
        self.error = ToolFailed(code, field, message, accepted, remedy)
