"""The settings of the evaluation, read once. No setting has a value in code.

The values come from `[evaluation]` of the shared configuration file named by
`$LIGHTMAPS_CONFIG` (data-model.md, section 1). Other tables belong to other projects and are
ignored.

`load` refuses, with `ConfigError` naming the file and the setting, a setting missing,
unknown, of the wrong type or outside its range, and an image named by two maps. Nothing is
converted: a whole number written as `40.0` or `"40"` is the wrong type, and a `bool` is not
a number; a distance may be written as a whole number. Every fault of the file is reported
in one error, one per line. The faults between maps are judged once every table has its
shape, as the tracer does.
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONFIG_VARIABLE: Final[str] = "LIGHTMAPS_CONFIG"
"""Names the shared configuration file. It must be set: there are no defaults to fall back on."""


class ConfigError(Exception):
    """The configuration cannot be used. The command stops before it reads anything else."""


@dataclass(frozen=True, slots=True)
class Scoring:
    """The settings that decide a score: the first eight rows of section 1."""

    wall_distance_cells: float
    portal_distance_cells: float
    portal_length_tolerance: float
    light_distance_cells: float
    blocked_share: float
    walls_off_step_cells: float
    overlap_tolerance_cells: float
    same_score_tolerance: float


@dataclass(frozen=True, slots=True)
class MapSettings:
    """One map: its reference in the references folder, its images and its grid."""

    name: str
    reference: str
    images: tuple[str, ...]
    columns: int
    rows: int


@dataclass(frozen=True, slots=True)
class Look:
    """How one verdict is drawn: a colour and a stroke; a dash of 0 is a solid line."""

    color: str
    width_px: int
    dash_px: int
    gap_px: int


@dataclass(frozen=True, slots=True)
class BlockedLook:
    """The cross drawn on a blocked portal."""

    color: str
    size_px: int


@dataclass(frozen=True, slots=True)
class PictureSettings:
    """The look and the file of a picture (`[evaluation.picture]`)."""

    format: Literal["webp"]
    quality: int
    cell_px: int
    map_dim: float
    casing: str
    found: Look
    missed: Look
    right: Look
    invented: Look
    blocked: BlockedLook
    portal_width_factor: float
    light_radius_px: int


@dataclass(frozen=True, slots=True)
class Settings:
    """Every setting of `[evaluation]`, and the file they were read from."""

    path: Path
    scoring: Scoring
    references_dir: Path
    stages_file: Path
    results_dir: Path
    maps: tuple[MapSettings, ...]
    """In order of their names."""
    picture: PictureSettings

    def map_for_image(self, image: str) -> MapSettings | None:
        """The map whose images include `image` (a name without its extension), or None."""
        return next((m for m in self.maps if image in m.images), None)


# The file as written. Each class states each setting's type and rule; none has a default.

_STRICT: Final = ConfigDict(strict=True, extra="forbid", frozen=True)
_LENIENT: Final = ConfigDict(strict=True, extra="ignore", frozen=True)

type _Positive = Annotated[float, Field(gt=0)]
type _NotNegative = Annotated[float, Field(ge=0)]
type _Count = Annotated[int, Field(gt=0)]
type _Pixels = Annotated[int, Field(ge=0)]
type _Text = Annotated[str, Field(min_length=1)]
type _Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class _LookTable(BaseModel):
    model_config = _STRICT
    color: _Colour
    width_px: _Count
    dash_px: _Pixels
    gap_px: _Pixels


class _BlockedTable(BaseModel):
    model_config = _STRICT
    color: _Colour
    size_px: _Count


class _PictureTable(BaseModel):
    model_config = _STRICT
    format: Literal["webp"]
    quality: Annotated[int, Field(ge=1, le=100)]
    cell_px: _Count
    map_dim: Annotated[float, Field(ge=0, le=1)]
    casing: _Colour
    found: _LookTable
    missed: _LookTable
    right: _LookTable
    invented: _LookTable
    blocked: _BlockedTable
    portal_width_factor: _Positive
    light_radius_px: _Count


class _MapTable(BaseModel):
    model_config = _STRICT
    reference: _Text
    images: Annotated[list[_Text], Field(min_length=1)]
    columns: _Count
    rows: _Count


class _EvaluationTable(BaseModel):
    model_config = _STRICT
    wall_distance_cells: _Positive
    portal_distance_cells: _Positive
    portal_length_tolerance: _NotNegative
    light_distance_cells: _Positive
    blocked_share: Annotated[float, Field(gt=0, le=1)]
    walls_off_step_cells: _Positive
    overlap_tolerance_cells: _Positive
    same_score_tolerance: _NotNegative
    references_dir: _Text
    stages_file: _Text
    results_dir: _Text
    maps: Annotated[dict[str, _MapTable], Field(min_length=1)]
    picture: _PictureTable


class _File(BaseModel):
    model_config = _LENIENT
    evaluation: _EvaluationTable


def load(environ: Mapping[str, str]) -> Settings:
    """The settings of the file `environ` names, or `ConfigError`."""
    location = environ.get(CONFIG_VARIABLE, "").strip()
    if not location:
        raise ConfigError(
            f"${CONFIG_VARIABLE} is not set: it must name the shared configuration file"
        )
    path = Path(location)
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"${CONFIG_VARIABLE} names {path}, which cannot be read: {exc}") from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc
    try:
        table = _File.model_validate(document).evaluation
    except ValidationError as exc:
        faults = [
            _fault(error["loc"], error["type"], error["msg"], error["input"])
            for error in exc.errors()
        ]
        raise _refusal(path, faults) from exc

    faults = _shared_images(table.maps)
    if faults:
        raise _refusal(path, faults)
    return _settings(path, table)


def _settings(path: Path, table: _EvaluationTable) -> Settings:
    picture = table.picture
    return Settings(
        path=path,
        scoring=Scoring(
            wall_distance_cells=table.wall_distance_cells,
            portal_distance_cells=table.portal_distance_cells,
            portal_length_tolerance=table.portal_length_tolerance,
            light_distance_cells=table.light_distance_cells,
            blocked_share=table.blocked_share,
            walls_off_step_cells=table.walls_off_step_cells,
            overlap_tolerance_cells=table.overlap_tolerance_cells,
            same_score_tolerance=table.same_score_tolerance,
        ),
        references_dir=Path(table.references_dir),
        stages_file=Path(table.stages_file),
        results_dir=Path(table.results_dir),
        maps=tuple(
            MapSettings(
                name=name,
                reference=m.reference,
                images=tuple(m.images),
                columns=m.columns,
                rows=m.rows,
            )
            for name, m in sorted(table.maps.items())
        ),
        picture=PictureSettings(
            format=picture.format,
            quality=picture.quality,
            cell_px=picture.cell_px,
            map_dim=picture.map_dim,
            casing=picture.casing,
            found=_look(picture.found),
            missed=_look(picture.missed),
            right=_look(picture.right),
            invented=_look(picture.invented),
            blocked=BlockedLook(color=picture.blocked.color, size_px=picture.blocked.size_px),
            portal_width_factor=picture.portal_width_factor,
            light_radius_px=picture.light_radius_px,
        ),
    )


def _look(table: _LookTable) -> Look:
    return Look(
        color=table.color, width_px=table.width_px, dash_px=table.dash_px, gap_px=table.gap_px
    )


def _shared_images(maps: Mapping[str, _MapTable]) -> list[str]:
    """An image names one map: each image a later map shares with an earlier one, by name."""
    owner: dict[str, str] = {}
    faults: list[str] = []
    for name, table in sorted(maps.items()):
        for image in table.images:
            first = owner.setdefault(image, name)
            if first != name:
                faults.append(
                    f"[evaluation].maps.{name}.images names {image!r}, an image of "
                    f"[evaluation].maps.{first}: an image is the image of one map"
                )
    return faults


def _refusal(path: Path, faults: list[str]) -> ConfigError:
    return ConfigError("\n".join(f"{path}: {fault}" for fault in faults))


def _setting(location: tuple[int | str, ...]) -> str:
    """`("evaluation", "maps", "castle", "images", 0)` as `[evaluation].maps.castle.images[0]`."""
    name = f"[{location[0]}]"
    for part in location[1:]:
        name += f"[{part}]" if isinstance(part, int) else f".{part}"
    return name


def _fault(location: tuple[int | str, ...], kind: str, message: str, given: object) -> str:
    name = _setting(location)
    if kind == "missing":
        return f"{name} is missing"
    if kind == "extra_forbidden":
        return f"{name} is unknown: there is no such setting"
    reason = message.removeprefix("Value error, ").replace("Input should be", "must be")
    if kind in ("too_short", "string_too_short"):
        return f"{name} must not be empty, got {given!r}"
    if kind == "string_pattern_mismatch" and name.endswith(("color", "casing")):
        reason = "must be a colour written #rrggbb"
    return f"{name} {reason}, got {given!r}"
