"""What the feed says about a call, in plain words (task T015; data-model.md section 7).

Summaries are written by the backend from the call and its result (FR-037). They say "portal",
never "door" (FR-032), and hold no identifier of a stored file and no image data: a result's
numbers and counts are used, never its identifiers, and a failure's text is cleaned first.

Task T010 adds the stated range of cells of a picture (``cells_range_text``).
"""

import re
from collections.abc import Mapping, Sequence
from typing import Final, cast

from tracer.agent.actions import (
    Action,
    CommitLights,
    CommitPortals,
    CommitWalls,
    ConvertPoints,
    CropRegion,
    DetectSegments,
    EndPhase,
    Finish,
    JoinEndpoints,
    MergeSegments,
    OverlayGeometry,
    OverlayGrid,
    Region,
    SnapPoints,
)
from tracer.agent.terms import to_user_terms
from tracer.fixed import DOCUMENT_ID_PREFIX, ID_HEX_DIGITS, IMAGE_ID_PREFIX

ELLIPSIS: Final[str] = "…"
"""What a shortened text ends with."""

_STORED_ID: Final[re.Pattern[str]] = re.compile(
    rf"\b(?P<kind>{re.escape(IMAGE_ID_PREFIX)}|{re.escape(DOCUMENT_ID_PREFIX)})"
    rf"[0-9a-f]{{{ID_HEX_DIGITS}}}\b"
)
_DATA_URI: Final[re.Pattern[str]] = re.compile(r"data:\S*")
_LONG_BLOB: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9+/_-]{40,}={0,2}")
_SPACES: Final[re.Pattern[str]] = re.compile(r"\s+")
_FAILED: Final[str] = "The action failed."


def shorten(text: str, max_chars: int) -> str:
    """The text on one line, at most ``max_chars`` long, ending in an ellipsis if it was cut.

    Runs of whitespace (spaces, tabs, line breaks) become one space and the ends are trimmed
    before the length is measured. A text that then fits is returned as it is. Otherwise the
    result is the first ``max_chars - 1`` characters, without trailing spaces, then the
    ellipsis: the result, ellipsis included, is never longer than ``max_chars``. With
    ``max_chars`` of 1 a text that does not fit becomes the ellipsis alone.
    """
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    flat = _SPACES.sub(" ", text).strip()
    if len(flat) <= max_chars:
        return flat
    return flat[: max_chars - 1].rstrip() + ELLIPSIS


def _num(value: float) -> str:
    """A number as the feed shows it: two decimal places at most, no trailing zeros."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _count(n: float, singular: str, plural: str | None = None) -> str:
    return f"{_num(n)} {singular if n == 1 else (plural or singular + 's')}"


def _join(parts: Sequence[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _items(walls: int, portals: int, lights: int) -> list[str]:
    parts = [
        _count(walls, "wall"),
        _count(portals, "portal"),
        _count(lights, "light source"),
    ]
    return [part for part, n in zip(parts, (walls, portals, lights), strict=True) if n]


def _region(region: Region | None) -> str:
    if region is None:
        return "the whole map"
    return (
        f"{_num(region.width)} by {_num(region.height)} cells "
        f"from column {_num(region.x)}, row {_num(region.y)}"
    )


def _scale(scale: float | None) -> str:
    return "" if scale is None else f", at scale {_num(scale)}"


def summarise_request(action: Action) -> str:
    """One plain sentence saying what the model asked for; units are cells."""
    match action:
        case CropRegion():
            return f"Crop {_region(action.region)}{_scale(action.scale)}."
        case OverlayGrid():
            return f"Draw the grid over {_region(action.region)}{_scale(action.scale)}."
        case OverlayGeometry():
            parts = _items(len(action.walls), len(action.portals), len(action.lights))
            if action.include_committed:
                parts.append("the committed items")
            what = _join(parts) if parts else "no items"
            return f"Draw {what} over {_region(action.region)}{_scale(action.scale)}."
        case ConvertPoints():
            source, target = (
                ("pixels", "grid cells") if action.from_unit == "px" else ("grid cells", "pixels")
            )
            return f"Convert {_count(len(action.points), 'point')} from {source} to {target}."
        case SnapPoints():
            near = (
                f"the nearest {' or '.join(action.targets)}"
                if action.targets
                else "the nearest grid feature"
            )
            within = (
                "" if action.tolerance is None else f", within {_count(action.tolerance, 'cell')}"
            )
            return f"Snap {_count(len(action.points), 'point')} to {near}{within}."
        case DetectSegments():
            most = (
                ""
                if action.max_candidates is None
                else f", at most {_count(action.max_candidates, 'candidate')}"
            )
            return (
                f"Look for line segments at least {_count(action.min_length, 'cell')} long "
                f"in {_region(action.region)}{most}."
            )
        case MergeSegments():
            what = _join(_items(len(action.walls), len(action.portals), 0)) or "no items"
            return f"Merge collinear pieces of {what}."
        case JoinEndpoints():
            what = _join(_items(len(action.walls), len(action.portals), 0)) or "no items"
            return f"Join the ends of {what}."
        case CommitWalls():
            return f"Commit {_count(len(action.walls), 'wall')}."
        case CommitPortals():
            return f"Commit {_count(len(action.portals), 'portal')}."
        case CommitLights():
            return f"Commit {_count(len(action.lights), 'light source')}."
        case EndPhase():
            return "Move on to the next phase."
        case Finish():
            return "Finish the trace."


def summarise_not_carried_out(action: Action, max_actions_per_step: int) -> str:
    """The line for an action beyond the step's limit, which was not carried out."""
    del action  # the line is the same for every action; the feed shows the tool's name beside it
    return (
        f"Not carried out: at most {_count(max_actions_per_step, 'action')} "
        f"{'is' if max_actions_per_step == 1 else 'are'} carried out in one step."
    )


def _clean(text: str) -> str:
    """A text from the toolbox or a commit check made fit for the feed (FR-037, FR-032)."""
    text = _DATA_URI.sub("", text)
    text = _STORED_ID.sub(lambda m: "the map" if m["kind"] == IMAGE_ID_PREFIX else "the file", text)
    text = _LONG_BLOB.sub("", text)
    return to_user_terms(_SPACES.sub(" ", text).strip())


def _failure(result: Mapping[str, object]) -> str:
    message = result.get("message")
    text = _clean(message) if isinstance(message, str) else ""
    accepted = result.get("accepted")
    if isinstance(accepted, str) and _clean(accepted):
        text = f"{text} Accepted: {_clean(accepted)}".strip()
    return text or _FAILED


def _int(result: Mapping[str, object], key: str) -> int | None:
    value = result.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _length(result: Mapping[str, object], key: str) -> int | None:
    value = result.get(key)
    return len(value) if isinstance(value, list) else None  # pyright: ignore[reportUnknownArgumentType]


def _mapping(result: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = result.get(key)
    return value if isinstance(value, Mapping) else {}  # pyright: ignore[reportUnknownVariableType]


def _picture(result: Mapping[str, object]) -> str:
    width, height = _int(result, "width_px"), _int(result, "height_px")
    if width is None or height is None:
        return "Returned a picture"
    return f"Returned a picture, {width} by {height} pixels"


def _success(name: str, result: Mapping[str, object]) -> str:
    result = to_user_terms(result)
    match name:
        case "crop_region":
            return _picture(result) + "."
        case "overlay_grid":
            lines = _int(result, "lines_drawn")
            return (
                _picture(result)
                + ("" if lines is None else f", with {_count(lines, 'grid line')}")
                + "."
            )
        case "overlay_geometry":
            drawn = _length(result, "drawn_ids")
            return (
                _picture(result)
                + ("" if drawn is None else f", with {_count(drawn, 'item')} drawn")
                + "."
            )
        case "convert_points":
            points = _length(result, "points")
            unit = "pixels" if result.get("unit") == "px" else "grid cells"
            return f"Converted {_count(points or 0, 'point')} to {unit}."
        case "snap_points":
            return _snap(result)
        case "detect_segments":
            return _detected(result)
        case "merge_segments" | "join_endpoints":
            return _provenance(name, result)
        case _:
            return "The action succeeded."


def _snap(result: Mapping[str, object]) -> str:
    raw = result.get("results")
    items = cast(list[object], raw) if isinstance(raw, list) else []
    entries = [cast(Mapping[str, object], e) for e in items if isinstance(e, Mapping)]
    snapped = [e for e in entries if e.get("snapped") is True]
    text = f"{len(snapped)} of {_count(len(entries), 'point')} snapped"
    distances = [d for e in snapped if isinstance(d := e.get("distance"), int | float)]
    if distances:
        text += f"; the largest move was {_count(max(distances), 'cell')}"
    return text + "."


def _detected(result: Mapping[str, object]) -> str:
    total = _int(result, "total_found")
    candidates = _length(result, "candidates") or 0
    chains = _length(result, "chains") or 0
    text = (
        f"Found {_count(candidates if total is None else total, 'candidate segment')}, "
        f"returned {candidates}, with {_count(chains, 'chain')}."
    )
    if result.get("truncated") is True:
        text += " There were more than were returned."
    return text


def _provenance(name: str, result: Mapping[str, object]) -> str:
    provenance = _mapping(result, "provenance")
    changed = _length(provenance, "derived") or 0
    removed = _length(provenance, "removed") or 0
    if name == "join_endpoints":
        return f"Joined ends: {_count(changed, 'item')} moved, {removed} removed."
    geometry = _mapping(result, "geometry")
    held = _items(
        _length(geometry, "walls") or 0,
        _length(geometry, "portals") or 0,
        _length(geometry, "lights") or 0,
    )
    return (
        f"Merged: {_count(changed, 'item')} changed, {removed} removed; "
        f"the result holds {_join(held) or 'no items'}."
    )


def summarise_outcome(name: str, succeeded: bool, result: Mapping[str, object]) -> str:
    """One plain sentence on how a call ended, from the tool's name and its result.

    ``result`` is the toolbox's result (or its error: ``message``, ``accepted``) in the
    toolbox's terms, or a refused commit's ``{"message": reason}``. Only counts and numbers of
    a result are used. The text of a failure is cleaned: stored-file identifiers, data URIs and
    long runs of encoded data are removed, and "door" becomes "portal".
    """
    if not succeeded:
        return _failure(result)
    return _success(name, result)


def cells_range_text(region_px: tuple[float, float, float, float], cell_size_px: int) -> str:
    """The stated range of cells of a picture (model-actions.md, "Reading coordinates off a
    picture"), from the region the tool REPORTED, in map pixels: (x, y, width, height).

    Each number is the pixel value divided by the cell size, to two decimal places.
    """
    if cell_size_px < 1:
        raise ValueError("cell_size_px must be at least 1")
    x, y, width, height = (value / cell_size_px for value in region_px)
    left, right, top, bottom = f"{x:.2f}", f"{x + width:.2f}", f"{y:.2f}", f"{y + height:.2f}"
    return (
        f"This picture shows columns {left} to {right} and rows {top} to {bottom} "
        f"({width:.2f} by {height:.2f} cells). Its left edge is x = {left}, "
        f"its right edge x = {right}, its top edge y = {top}, its bottom edge y = {bottom}."
    )
