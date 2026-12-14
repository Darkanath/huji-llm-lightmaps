"""The picture of one trace: the reference and the trace drawn over the map (research R12;
data-model.md sections 1 and 7; plan.md, "Pictures"; spec FR-031).

Bottom to top: the darkened map; the reference found; the trace right; the reference missed;
the trace invented; the blocked marks; and under the map the legend strip. So what is wrong
is never hidden under what is right. Kind is told by shape (a wall is a line, a portal a
wider line with a tick across each end, a light source a ring for the reference's and a disc
for the trace's), verdict by colour and stroke together. Wall verdicts are drawn by length:
the found and the missed part of one reference piece each get their look.

Every colour, width and size of a look is a setting of `[evaluation.picture]`. What is laid
out here in code (the casing's width, the ticks, the legend strip) is covered by
`DRAWING_VERSION`, which is part of every picture's fingerprint: change the drawing, raise
the version, and new pictures are drawn beside the old ones.

A picture is named by its trace and a fingerprint of everything it was drawn from, and a
file of that name is never rewritten (spec FR-028a).
"""

import dataclasses
import hashlib
import io
import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from PIL import Image, ImageDraw, ImageFont

from evaluation.config import Look, PictureSettings, Scoring
from evaluation.geometry import Interval, Piece, Point, length
from evaluation.items import Items
from evaluation.score import Score
from evaluation.uvtt import Reference
from evaluation.walls import Part

DRAWING_VERSION: Final = 1
"""Raised with any change to what `draw` draws."""

_CASING_PX: Final = 2
"""How far the casing shows on each side of a line (--stroke-casing)."""
_LEGEND: Final = (
    "reference, found",
    "reference, missed",
    "trace, right",
    "trace, invented",
    "portal blocked",
)

type _XY = tuple[float, float]


# --- The name ---------------------------------------------------------------------------


def _sha256(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def picture_settings_sha256(picture: PictureSettings) -> str:
    """SHA-256 over the picture settings and the version of the drawing code."""
    return _sha256({"drawing": DRAWING_VERSION, "picture": dataclasses.asdict(picture)})


def fingerprint(reference_sha256: str, scoring: Scoring, picture: PictureSettings) -> str:
    """The first 12 digits of SHA-256 over the reference (by the SHA-256 of its file's
    bytes), the scoring settings, the picture settings and the drawing's version."""
    return _sha256(
        {
            "reference": reference_sha256,
            "scoring": dataclasses.asdict(scoring),
            "picture": picture_settings_sha256(picture),
        }
    )[:12]


def file_name(trace: str, reference_sha256: str, scoring: Scoring, picture: PictureSettings) -> str:
    """`<trace>-<fingerprint>.webp`; `trace` is a trace id, or a file's name without its
    extension. A character of it that is not a letter, a digit, a dot, a hyphen or an
    underscore is written as an underscore, so the name is a file's name and nothing more."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", trace)
    return f"{safe}-{fingerprint(reference_sha256, scoring, picture)}.{picture.format}"


# --- Shapes, in pixels ------------------------------------------------------------------


class _Shape(Protocol):
    def paint(self, draw: ImageDraw.ImageDraw, colour: str, grow: int) -> None:
        """Draw the shape in `colour`, `grow` pixels larger on every side."""
        ...


@dataclass(frozen=True, slots=True)
class _Line:
    a: _XY
    b: _XY
    width: int
    dash: int
    """0 is a solid line."""
    gap: int

    def paint(self, draw: ImageDraw.ImageDraw, colour: str, grow: int) -> None:
        width = self.width + 2 * grow
        if self.dash == 0:
            draw.line([self.a, self.b], fill=colour, width=width)
            return
        (ax, ay), (bx, by) = self.a, self.b
        size = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / (size or 1.0), (by - ay) / (size or 1.0)
        at = 0.0
        while at < size:
            end = min(at + self.dash, size)
            draw.line(
                [(ax + at * ux, ay + at * uy), (ax + end * ux, ay + end * uy)],
                fill=colour,
                width=width,
            )
            at += self.dash + self.gap


@dataclass(frozen=True, slots=True)
class _Ring:
    """A light source of the reference: hollow, its stroke outside `radius`."""

    centre: _XY
    radius: int
    width: int

    def paint(self, draw: ImageDraw.ImageDraw, colour: str, grow: int) -> None:
        reach = self.radius + self.width + grow
        (x, y) = self.centre
        draw.ellipse(
            [x - reach, y - reach, x + reach, y + reach],
            outline=colour,
            width=self.width + 2 * grow,
        )


@dataclass(frozen=True, slots=True)
class _Disc:
    """A light source of the trace: filled."""

    centre: _XY
    radius: int

    def paint(self, draw: ImageDraw.ImageDraw, colour: str, grow: int) -> None:
        reach = self.radius + grow
        (x, y) = self.centre
        draw.ellipse([x - reach, y - reach, x + reach, y + reach], fill=colour)


def _portal(a: _XY, b: _XY, verdict: Look, factor: float) -> list[_Shape]:
    """A portal: a line wider than a wall's, with a solid tick across each end."""
    width = round(verdict.width_px * factor)
    size = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    nx, ny = -(b[1] - a[1]) / size * 2 * width, (b[0] - a[0]) / size * 2 * width
    return [
        _Line(a, b, width, verdict.dash_px, verdict.gap_px),
        *(_Line((x - nx, y - ny), (x + nx, y + ny), width, 0, 0) for x, y in (a, b)),
    ]


def _light(centre: _XY, verdict: Look, radius: int, of_reference: bool) -> _Shape:
    return _Ring(centre, radius, verdict.width_px) if of_reference else _Disc(centre, radius)


def _cross(centre: _XY, size: int, width: int) -> list[_Shape]:
    half = size / 2
    (x, y) = centre
    return [
        _Line((x - half, y - half), (x + half, y + half), width, 0, 0),
        _Line((x - half, y + half), (x + half, y - half), width, 0, 0),
    ]


def _paint(draw: ImageDraw.ImageDraw, shapes: Sequence[_Shape], colour: str, casing: str) -> None:
    """The shapes in `colour`, every one over the casing of all of them."""
    for shape in shapes:
        shape.paint(draw, casing, _CASING_PX)
    for shape in shapes:
        shape.paint(draw, colour, 0)


def _hole(draw: ImageDraw.ImageDraw, centre: _XY, radius: int, casing: str) -> None:
    """The dark middle of an invented light source: its stroke is broken, as an invented
    line's is."""
    _Disc(centre, max(1, radius // 3)).paint(draw, casing, 0)


# --- The drawing ------------------------------------------------------------------------


def _split[T](items: Iterable[T], unmatched: Iterable[T]) -> tuple[list[T], list[T]]:
    """`items` as those matched and those not: each of `unmatched` takes one equal item."""
    left = Counter(unmatched)
    matched: list[T] = []
    rest: list[T] = []
    for item in items:
        if left[item] > 0:
            left[item] -= 1
            rest.append(item)
        else:
            matched.append(item)
    return matched, rest


def _stretches(parts: Sequence[Part], within: bool) -> list[Piece]:
    """The stretches of the pieces that are within the distance of the other side, or
    beyond it."""
    stretches: list[Piece] = []
    for part in parts:
        a, b, size = part.piece.a, part.piece.b, length(part.piece)
        intervals: tuple[Interval, ...] = part.within if within else part.beyond
        for start, end in intervals:
            if end > start:
                stretches.append(
                    Piece(
                        Point(a.x + (b.x - a.x) * start / size, a.y + (b.y - a.y) * start / size),
                        Point(a.x + (b.x - a.x) * end / size, a.y + (b.y - a.y) * end / size),
                    )
                )
    return stretches


def draw(reference: Reference, traced: Items, score: Score, look: PictureSettings) -> Image.Image:
    """The picture of a trace's `traced` items and their `score` against `reference`."""
    cell = look.cell_px
    origin = reference.grid.origin or Point(0.0, 0.0)
    width, height = round(reference.grid.columns * cell), round(reference.grid.rows * cell)
    keep = 1 - look.map_dim

    def dimmed(value: int) -> int:
        return round(value * keep)

    def px(point: Point) -> _XY:
        return ((point.x - origin.x) * cell, (point.y - origin.y) * cell)

    strip_rows = _legend_places(look, width)[-1][1] + 1
    canvas = Image.new("RGB", (width, height + strip_rows * cell), look.casing)
    with Image.open(io.BytesIO(reference.image)) as source:
        # Pillow's own types for these two are partly unknown.
        map_image = source.convert("RGB").resize(  # type: ignore[reportUnknownMemberType]
            (width, height), Image.Resampling.LANCZOS
        )
    canvas.paste(map_image.point(dimmed), (0, 0))  # type: ignore[reportUnknownMemberType]
    pen = ImageDraw.Draw(canvas)

    found_portals, missed_portals = _split(
        (portal.piece for portal in reference.items.portals), score.portals.missing
    )
    right_portals, invented_portals = _split(traced.portals, score.portals.extra)
    found_lights, missed_lights = _split(
        (light.position for light in reference.items.lights), score.lights.missing
    )
    right_lights, invented_lights = _split(traced.lights, score.lights.extra)
    walls = score.walls

    def layer(
        verdict: Look,
        wall_stretches: Sequence[Piece],
        portals: Iterable[Piece],
        lights: Iterable[Point],
        of_reference: bool,
    ) -> None:
        shapes: list[_Shape] = [
            _Line(px(w.a), px(w.b), verdict.width_px, verdict.dash_px, verdict.gap_px)
            for w in wall_stretches
        ]
        for portal in portals:
            shapes += _portal(px(portal.a), px(portal.b), verdict, look.portal_width_factor)
        shapes += [_light(px(p), verdict, look.light_radius_px, of_reference) for p in lights]
        _paint(pen, shapes, verdict.color, look.casing)

    layer(look.found, _stretches(walls.reference_parts, True), found_portals, found_lights, True)
    layer(
        look.right,
        _stretches(walls.traced_parts, True),
        (p.piece for p in right_portals),
        (light.position for light in right_lights),
        False,
    )
    layer(
        look.missed, _stretches(walls.reference_parts, False), missed_portals, missed_lights, True
    )
    layer(
        look.invented,
        _stretches(walls.traced_parts, False),
        (p.piece for p in invented_portals),
        (light.position for light in invented_lights),
        False,
    )
    for light in invented_lights:
        _hole(pen, px(light.position), look.light_radius_px, look.casing)

    for blocked in score.portals.blocked:
        (ax, ay), (bx, by) = px(blocked.piece.a), px(blocked.piece.b)
        middle = ((ax + bx) / 2, (ay + by) / 2)
        _paint(
            pen,
            _cross(middle, look.blocked.size_px, look.missed.width_px),
            look.blocked.color,
            look.casing,
        )

    # The strip's own ground, over whatever an item on the map's lower edge drew into it.
    pen.rectangle([0, height, width, canvas.height], fill=look.casing)
    _legend(pen, look, width, height)
    return canvas


def _legend_font(look: PictureSettings) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=look.cell_px / 3)


def _legend_reach(look: PictureSettings, place: int) -> float:
    """How far the mark of entry `place` reaches from its middle: a light source's marker
    with its stroke and casing, or the blocked portal's tick."""
    verdicts = (look.found, look.missed, look.right, look.invented)
    if place == len(verdicts):
        return round(look.missed.width_px * look.portal_width_factor) / 2 + _CASING_PX
    stroke = verdicts[place].width_px if place < 2 else 0
    return min(look.light_radius_px, look.cell_px // 4) + stroke + _CASING_PX


def _legend_text_at(look: PictureSettings, place: int) -> float:
    """Where the name of entry `place` starts, from the entry's left: after a sample line
    and, for the four looks, a light source's marker."""
    pad, sample, reach = look.cell_px / 8, look.cell_px * 3 / 4, _legend_reach(look, place)
    return pad + sample + pad + 2 * reach + pad


def _legend_places(look: PictureSettings, width: int) -> list[tuple[float, int]]:
    """The left edge and the row of each entry: left to right, a new row where the next
    entry does not fit, so the strip reads on a map of any width."""
    font, pad = _legend_font(look), look.cell_px / 8
    places: list[tuple[float, int]] = []
    left, row = 0.0, 0
    for place, name in enumerate(_LEGEND):
        size = _legend_text_at(look, place) + font.getlength(name) + 2 * pad
        if left > 0 and left + size > width:
            left, row = 0.0, row + 1
        places.append((left, row))
        left += size
    return places


def _legend(pen: ImageDraw.ImageDraw, look: PictureSettings, width: int, top: int) -> None:
    """The strip under the map: for each look a wall, a light source and its name; for a
    blocked portal, a missed portal with its cross."""
    cell = look.cell_px
    pad, sample = cell / 8, cell * 3 / 4
    radius = min(look.light_radius_px, cell // 4)
    font = _legend_font(look)
    looks = (look.found, look.missed, look.right, look.invented)
    for place, (left, row) in enumerate(_legend_places(look, width)):
        y = top + row * cell + cell / 2
        reach = _legend_reach(look, place)
        if place < len(looks):
            verdict = looks[place]
            centre = (left + pad + sample + pad + reach, y)
            shapes: list[_Shape] = [
                _Line(
                    (left + pad, y),
                    (left + pad + sample, y),
                    verdict.width_px,
                    verdict.dash_px,
                    verdict.gap_px,
                ),
                _light(centre, verdict, radius, place < 2),
            ]
            _paint(pen, shapes, verdict.color, look.casing)
            if verdict.dash_px > 0:
                _hole(pen, centre, radius, look.casing)
            colour = verdict.color
        else:
            a, b = (left + pad + reach, y), (left + pad + reach + sample, y)
            _paint(
                pen,
                _portal(a, b, look.missed, look.portal_width_factor),
                look.missed.color,
                look.casing,
            )
            _paint(
                pen,
                _cross(((a[0] + b[0]) / 2, y), look.blocked.size_px, look.missed.width_px),
                look.blocked.color,
                look.casing,
            )
            colour = look.blocked.color
        pen.text(
            (left + _legend_text_at(look, place), y),
            _LEGEND[place],
            fill=colour,
            font=font,
            anchor="lm",
        )


# --- The file ---------------------------------------------------------------------------


def ensure(
    path: Path, reference: Reference, traced: Items, score: Score, look: PictureSettings
) -> bool:
    """Draw and write the picture at `path` unless a file of that name exists; whether it
    was drawn. An existing picture is reused, never rewritten."""
    if path.exists():
        return False
    image = draw(reference, traced, score, look)
    with path.open("xb") as file:
        image.save(file, format=look.format.upper(), quality=look.quality)
    return True
