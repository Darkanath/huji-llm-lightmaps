"""The data file of a run, `data_version` 1.2.0 (contracts/data-file.md; data-model.md
section 6): its model, how it is built from what a run found and scored, and how it is
written and read. Older files are read too: in 1.1.0 portals' missing and extra are whole
portals left over by the matching; in 1.0.0 also found and right are by count, with no
portal lengths.

The file holds no date, no label and no folder, only file names, and every number unrounded,
so the same traces, references and settings give the same bytes (spec SC-007). A value that
is not known or not a number is null. A reader accepts fields it does not know.

`evaluation/contracts/data-file.schema.json` is `schema_text()`; a test holds the two equal.
"""

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Final, Literal, Self

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from evaluation.config import Scoring
from evaluation.geometry import Piece, Point
from evaluation.items import NotScored, Reason
from evaluation.record import ModelUse
from evaluation.score import Score
from evaluation.stages import NOT_GIVEN, StageList, who
from evaluation.traces import Trace
from evaluation.uvtt import Reference

DATA_VERSION: Final = "1.2.0"
COUNTED_PORTALS: Final = "1.0.0"
"""The data version whose portals were found and right by count, with no lengths."""

type Way = Literal["single agent", "team, unsegmented", "team, segmented", "not known"]
"""The way of tracing (data-model.md section 8); not known for an export alone."""


class DataFileFault(Exception):
    """A file is not a data file, or cannot be read: `<path>: <fault>`."""


class _Data(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class PointData(_Data):
    x: float
    y: float


class ScoringData(_Data):
    wall_distance_cells: float
    portal_distance_cells: float
    portal_length_tolerance: float
    light_distance_cells: float
    blocked_share: float
    walls_off_step_cells: float
    overlap_tolerance_cells: float
    same_score_tolerance: float


class GridData(_Data):
    columns: int
    rows: int
    cell_size_px: int
    origin: PointData


class ReferenceData(_Data):
    map: str
    file: str
    sha256: str
    grid: GridData
    wall_polylines: int
    wall_pieces: int
    wall_length: float
    portals: int
    lights: int


class CountsData(_Data):
    given: int
    scored: int
    not_scored: int
    skipped: int
    stage_not_given: int
    record_and_export_disagree: int


class ModelData(_Data):
    roles: tuple[str, ...]
    """The roles that used this model at this effort; none for the single agent."""
    id: str
    name: str
    effort: str


class CostData(_Data):
    amount: str
    """The record's own text."""
    currency: str


def _shares_follow_the_rules(
    reference: float,
    traced: float,
    found: float | None,
    right: float | None,
    combined: float | None,
) -> None:
    """`found` is null exactly when there is nothing to find, `right` exactly when nothing
    was placed, `combined` exactly when `found` is."""
    if (found is None) != (reference == 0):
        raise ValueError("found is null exactly when the reference has none")
    if (right is None) != (traced == 0):
        raise ValueError("right is null exactly when the trace has none")
    if (combined is None) != (found is None):
        raise ValueError("combined is null exactly when found is")


class WallsData(_Data):
    pieces: int
    reference_length: float
    traced_length: float
    found_length: float
    right_length: float
    found: float | None
    right: float | None
    combined: float | None
    off: float | None

    @model_validator(mode="after")
    def _rules(self) -> Self:
        _shares_follow_the_rules(
            self.reference_length, self.traced_length, self.found, self.right, self.combined
        )
        if (self.off is None) != (self.found_length == 0):
            raise ValueError("off is null exactly when nothing was found")
        return self


class EndsData(_Data):
    a: PointData
    b: PointData


class ExtraPortalData(_Data):
    id: str | None
    a: PointData
    b: PointData


class BlockedData(_Data):
    a: PointData
    b: PointData
    covered: float


class PortalsData(_Data):
    reference: int
    traced: int
    matched: int
    reference_length: float | None = None
    traced_length: float | None = None
    found_length: float | None = None
    right_length: float | None = None
    """The four lengths are in every file from 1.1.0, where found and right are by length; a
    file of 1.0.0 has none of them, and its found and right are by count."""
    found: float | None
    right: float | None
    combined: float | None
    missing: tuple[EndsData, ...]
    """From 1.2.0 the stretches of reference portals with no traced portal within the
    portal distance; before, the reference portals not matched."""
    extra: tuple[ExtraPortalData, ...]
    """From 1.2.0 the stretches of traced portals with no reference portal within the
    portal distance, with their portal's id; before, the traced portals not matched."""
    blocked: tuple[BlockedData, ...]
    """Each is also in `missing`, whole, by position."""

    @property
    def has_lengths(self) -> bool:
        return self.reference_length is not None

    @model_validator(mode="after")
    def _rules(self) -> Self:
        lengths = (self.reference_length, self.traced_length, self.found_length, self.right_length)
        if all(length is None for length in lengths):
            _shares_follow_the_rules(
                self.reference, self.traced, self.found, self.right, self.combined
            )
        elif self.reference_length is None or self.traced_length is None or None in lengths:
            raise ValueError("the portal lengths are all given or none of them")
        else:
            _shares_follow_the_rules(
                self.reference_length, self.traced_length, self.found, self.right, self.combined
            )
        return self


class PlaceData(_Data):
    position: PointData


class ExtraLightData(_Data):
    id: str | None
    position: PointData


class LightsData(_Data):
    reference: int
    traced: int
    matched: int
    found: float | None
    right: float | None
    combined: float | None
    missing: tuple[PlaceData, ...]
    extra: tuple[ExtraLightData, ...]

    @model_validator(mode="after")
    def _rules(self) -> Self:
        _shares_follow_the_rules(self.reference, self.traced, self.found, self.right, self.combined)
        return self


class RowData(_Data):
    """One scored trace."""

    trace: str
    """The trace id, or an export's file name."""
    trace_id: str | None
    record_file: str | None
    export_file: str | None
    scored_from: Literal["record", "export"]
    record_reason: Reason | None
    """Why the record beside the export gave no items, when the trace is scored from the
    export for that; null otherwise (data-model.md section 3, "One trace, one row")."""
    export_agrees: bool | None
    map: str
    stage: str
    stage_uncertain: str | None
    name: str | None
    traced_by: Literal["single agent", "team"] | None
    way: Way
    segmented: bool | None
    tiles: int | None
    models: tuple[ModelData, ...]
    model_group: str | None
    ending: str | None
    failed_tiles: tuple[int, ...]
    grid_unconfirmed: bool | None
    started_at: str | None
    elapsed_seconds: float | None
    cost: CostData | None
    walls: WallsData
    portals: PortalsData
    lights: LightsData
    picture: str
    """Relative to the results folder."""


class NotScoredData(_Data):
    trace: str
    file: str
    reason: Reason
    detail: str | None


class DataFile(_Data):
    data_version: str
    settings: ScoringData
    picture_settings_sha256: str
    references: tuple[ReferenceData, ...]
    counts: CountsData
    rows: tuple[RowData, ...]
    not_scored: tuple[NotScoredData, ...]
    skipped: tuple[str, ...]

    @model_validator(mode="after")
    def _counted(self) -> Self:
        counts = self.counts
        if (counts.scored, counts.not_scored, counts.skipped) != (
            len(self.rows),
            len(self.not_scored),
            len(self.skipped),
        ) or counts.given != counts.scored + counts.not_scored:
            raise ValueError("counts do not add up to the rows, the not scored and the skipped")
        if self.data_version != COUNTED_PORTALS and not all(
            row.portals.has_lengths for row in self.rows
        ):
            raise ValueError(f"data version {self.data_version} needs the portal lengths")
        return self


# --- Building ---------------------------------------------------------------------------


def _point(point: Point) -> PointData:
    return PointData(x=point.x, y=point.y)


def _ends(piece: Piece) -> dict[str, PointData]:
    return {"a": _point(piece.a), "b": _point(piece.b)}


def scoring_data(scoring: Scoring) -> ScoringData:
    return ScoringData(**dataclasses.asdict(scoring))


def reference_data(reference: Reference) -> ReferenceData:
    grid, counts = reference.grid, reference.counts
    return ReferenceData(
        map=reference.map,
        file=reference.file,
        sha256=reference.sha256,
        grid=GridData(
            # A reference's grid is its map's, whole cells, and it always has an origin.
            columns=int(grid.columns),
            rows=int(grid.rows),
            cell_size_px=grid.cell_size_px,
            origin=_point(grid.origin or Point(0.0, 0.0)),
        ),
        wall_polylines=counts.polylines,
        wall_pieces=counts.pieces,
        wall_length=counts.wall_length,
        portals=counts.portals,
        lights=counts.lights,
    )


def _models(uses: Sequence[ModelUse]) -> tuple[ModelData, ...]:
    """One entry for each model and effort, with the roles that used it, in first order."""
    roles: dict[tuple[str, str, str], list[str]] = {}
    for use in uses:
        roles.setdefault((use.model_id, use.name, use.effort), []).extend(
            [use.role] if use.role is not None else []
        )
    return tuple(
        ModelData(roles=tuple(names), id=model_id, name=name, effort=effort)
        for (model_id, name, effort), names in roles.items()
    )


def _model_group(models: Sequence[ModelData]) -> str | None:
    """ "Sonnet, high" when every role has the same; else each role with its own."""
    if len(models) == 1:
        return f"{models[0].name}, {models[0].effort}"
    return "; ".join(f"{', '.join(m.roles)}: {m.name}, {m.effort}" for m in models) or None


def _scores(score: Score) -> tuple[WallsData, PortalsData, LightsData]:
    walls, portals, lights, combined = score.walls, score.portals, score.lights, score.combined
    return (
        WallsData(
            pieces=walls.pieces,
            reference_length=walls.reference_length,
            traced_length=walls.traced_length,
            found_length=walls.found_length,
            right_length=walls.right_length,
            found=walls.found,
            right=walls.right,
            combined=combined.walls,
            off=walls.off,
        ),
        PortalsData(
            reference=portals.reference,
            traced=portals.traced,
            matched=portals.matched,
            reference_length=portals.reference_length,
            traced_length=portals.traced_length,
            found_length=portals.found_length,
            right_length=portals.right_length,
            found=portals.found,
            right=portals.right,
            combined=combined.portals,
            missing=tuple(EndsData(**_ends(piece)) for piece in portals.missing),
            extra=tuple(ExtraPortalData(id=p.id, **_ends(p.piece)) for p in portals.extra),
            blocked=tuple(
                BlockedData(covered=b.covered, **_ends(b.piece)) for b in portals.blocked
            ),
        ),
        LightsData(
            reference=lights.reference,
            traced=lights.traced,
            matched=lights.matched,
            found=lights.found,
            right=lights.right,
            combined=combined.lights,
            missing=tuple(PlaceData(position=_point(p)) for p in lights.missing),
            extra=tuple(
                ExtraLightData(id=light.id, position=_point(light.position))
                for light in lights.extra
            ),
        ),
    )


def row_data(
    trace: Trace, score: Score, export_agrees: bool | None, stages: StageList, picture: str
) -> RowData:
    """The row of a scored trace: what its record and export say, its stage, and its score.

    A stage is given by trace id, so a trace scored from the export beside a record that
    gave no items still has one; who traced it is then not known, since the stage speaks
    only where a record is known to be silent.
    """
    record, export, unread = trace.record, trace.export, trace.unread_record
    placed = stages.place(trace.name) if trace.named_by_id else None
    walls, portals, lights = _scores(score)
    way: Way = "not known"
    traced_by: Literal["single agent", "team"] | None = None
    segmented: bool | None = None
    models: tuple[ModelData, ...] = ()
    if record is not None:
        by, segmented = who(record.traced_by, record.segmented, placed.stage if placed else None)
        traced_by = "single agent" if by == "single" else "team"
        way = traced_by if by == "single" else f"team, {'' if segmented else 'un'}segmented"  # type: ignore[assignment]
        models = _models(record.models)
    return RowData(
        trace=trace.name,
        trace_id=trace.name if trace.named_by_id else None,
        record_file=record.record_file if record else (unread.file if unread else None),
        export_file=export.export_file if export else None,
        scored_from="record" if record else "export",
        record_reason=unread.reason if unread else None,
        export_agrees=export_agrees,
        map=trace.map,
        stage=placed.stage.name if placed else NOT_GIVEN,
        stage_uncertain=placed.trace.uncertain if placed else None,
        name=placed.trace.name if placed else None,
        traced_by=traced_by,
        way=way,
        segmented=segmented,
        tiles=record.tiles if record else None,
        models=models,
        model_group=_model_group(models),
        ending=record.ending.kind if record else None,
        failed_tiles=record.ending.failed_tiles if record else (),
        grid_unconfirmed=export.grid_unconfirmed if export else None,
        started_at=record.started_at if record else None,
        elapsed_seconds=record.elapsed_seconds if record else None,
        cost=CostData(amount=record.cost.amount, currency=record.cost.currency) if record else None,
        walls=walls,
        portals=portals,
        lights=lights,
        picture=picture,
    )


def build(
    settings: ScoringData,
    picture_settings_sha256: str,
    references: Sequence[ReferenceData],
    rows: Sequence[RowData],
    not_scored: Sequence[NotScored],
    skipped: Sequence[str],
) -> DataFile:
    """The data file of a run: the rows in their order, and the counts."""
    ordered = sorted(
        rows, key=lambda row: (row.map, row.started_at is None, row.started_at or "", row.trace)
    )
    return DataFile(
        data_version=DATA_VERSION,
        settings=settings,
        picture_settings_sha256=picture_settings_sha256,
        references=tuple(references),
        counts=CountsData(
            given=len(rows) + len(not_scored),
            scored=len(rows),
            not_scored=len(not_scored),
            skipped=len(skipped),
            stage_not_given=sum(row.stage == NOT_GIVEN for row in rows),
            record_and_export_disagree=sum(row.export_agrees is False for row in rows),
        ),
        rows=tuple(ordered),
        not_scored=tuple(
            NotScoredData(trace=n.trace, file=n.file, reason=n.reason, detail=n.detail)
            for n in not_scored
        ),
        skipped=tuple(skipped),
    )


# --- Writing and reading ----------------------------------------------------------------


def dumps(data: DataFile) -> str:
    """The file's text: keys in the model's order, one space of indentation, a line feed
    at the end, numbers by the shortest form that reads back the same."""
    return (
        json.dumps(data.model_dump(mode="json"), indent=1, ensure_ascii=False, allow_nan=False)
        + "\n"
    )


def write(path: Path, data: DataFile) -> None:
    """Create the file at `path`; `FileExistsError` when there is one: never written over."""
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(dumps(data))


def read(path: Path) -> DataFile:
    """The data file at `path`, or `DataFileFault`."""
    try:
        return DataFile.model_validate_json(path.read_bytes())
    except OSError as exc:
        raise DataFileFault(f"{path}: cannot be read: {exc}") from exc
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise DataFileFault(
            f"{path}: not a data file: {where + ': ' if where else ''}{first['msg']}"
        ) from exc


def schema_text() -> str:
    """The JSON Schema of the model, as `contracts/data-file.schema.json` holds it."""
    return json.dumps(DataFile.model_json_schema(), indent=1) + "\n"
