"""Every setting of the tracer, read once at startup. No setting has a value in code.

The values come from the shared configuration file named by ``$LIGHTMAPS_CONFIG``
(``config/lightmaps.toml``): all of ``[tracer]``, all of ``[workspace]`` and the one setting of
``[toolbox]`` the workspace shares, ``max_input_image_px`` (data-model.md, section 1; plan.md,
"Configuration"). Other tables belong to other services and are ignored.

``load`` refuses, with ``ConfigError`` naming the file and the setting, for every check of
"Checks at startup": a setting missing, unknown, of the wrong type or outside its range; a
provider or a model of ``[workspace]`` without its table, or the reverse; an adapter not in the
registry; an effort level the model's adapter does not accept; no phases, a phase without a
name, a prompt file or ``system.md`` that does not exist; a feed too short for the step limit; a
currency that is not three capital letters; a records folder that cannot be written. Nothing is
converted: a whole number written as ``60.0`` or ``"60"`` is the wrong type, a ``bool`` is not a
number, and money is text holding a decimal (research R13), parsed to ``Decimal``. Every fault
of the file is reported in one error, one per line.

Three things are parameters of ``load``, not settings and not constants: the environment, the
folder of the prompts, and the adapters of the registry, each name with the effort levels that
adapter accepts (``tracer.adapters.registry.effort_levels``), so that tests point them at their
own. This module names no adapter and imports none. A provider's API key is never read here:
the file holds only the name of its variable, and a key that is absent is not an error.
"""

import re
import tempfile
import tomllib
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Annotated, Final, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
)

from tracer.fixed import (
    BYTES_PER_MEGABYTE,
    SYSTEM_PROMPT_FILE,
    TEAM_ROLE_ORDER,
    TEAM_TOOLS,
    USER_MODEL,
)

CONFIG_VARIABLE: Final[str] = "LIGHTMAPS_CONFIG"
"""Names the shared configuration file. It must be set: there are no defaults to fall back on."""

type Theme = Literal["dark", "light"]
type PortalState = Literal["closed", "open"]


class ConfigError(Exception):
    """The configuration cannot be used. Raised at startup, never while serving."""


# What the rest of the service is given: checked, frozen, typed.


@dataclass(frozen=True, slots=True)
class Prices:
    """Four prices, per million tokens, in the currency of the settings."""

    input: Decimal
    cached_input: Decimal
    cache_write: Decimal
    output: Decimal


@dataclass(frozen=True, slots=True)
class ModelSettings:
    """``models.<id>``: one model of ``[workspace]``."""

    id: str
    """The id the workspace shows and a trace is started with."""
    provider_id: str
    """The id of the provider of ``[workspace]`` that lists the model."""
    provider_model: str
    """The provider's own identifier of the model."""
    effort: str
    """The level the adapter passes in its provider's own parameter. ``load`` checked that it is
    one of the levels the adapter accepts; whether this model takes it is the provider's answer."""
    prices: Prices
    """The list prices the cost estimate is made from (FR-066)."""


@dataclass(frozen=True, slots=True)
class ProviderSettings:
    """``providers.<id>``: one provider of ``[workspace]``."""

    id: str
    adapter: str
    """The name of an adapter of the registry."""
    key_variable: str
    """The name of the environment variable that holds the API key; the key is not read here."""


@dataclass(frozen=True, slots=True)
class Phase:
    """One phase of the trace, in order."""

    name: str
    """Shown to the user."""
    prompt: str
    """The prompt's file name, in the prompts folder."""
    prompt_path: Path
    """The prompt file, in the folder ``load`` was given. It exists."""


@dataclass(frozen=True, slots=True)
class LightDefaults:
    """What an exported light source gets besides its position (``light.*``)."""

    range: float
    """In grid cells."""
    color: str
    """``#rrggbb``."""
    intensity: float


@dataclass(frozen=True, slots=True)
class PortalDefaults:
    """What an exported portal gets besides its position (``portal.*``)."""

    state: PortalState


@dataclass(frozen=True, slots=True)
class AcceptedFormat:
    """One image format a map may be loaded in, as ``[workspace]`` states it."""

    id: str
    label: str
    extensions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkspaceModel:
    id: str
    name: str
    description: str | None


@dataclass(frozen=True, slots=True)
class WorkspaceProvider:
    id: str
    name: str
    models: tuple[WorkspaceModel, ...]
    """In the order the file lists them."""


@dataclass(frozen=True, slots=True)
class WorkspaceSettings:
    """``[workspace]`` and ``[toolbox].max_input_image_px``, read unchanged."""

    accepted_formats: tuple[AcceptedFormat, ...]
    max_file_size_mb: int
    max_columns: int
    exact_fit_suggestions: int
    max_zoom_percent: int
    default_theme: Theme
    show_tool_calls: bool
    providers: tuple[WorkspaceProvider, ...]
    max_input_image_px: int
    """The largest longer side of a map, inclusive."""

    @property
    def max_file_size_bytes(self) -> int:
        """The largest map file, inclusive."""
        return self.max_file_size_mb * BYTES_PER_MEGABYTE


type AgentChoice = Literal["team", "single"]
"""Who traces (``[tracer].agent``)."""

type RoleName = Literal["walls", "portals", "lights", "reviewer"]
"""The four roles that have one prompt and one list of tools each."""


@dataclass(frozen=True, slots=True)
class TeamLimits:
    """The cap and the time limit of a trace of the team, for one of its two modes."""

    budget_cap: Decimal
    max_trace_seconds: float


@dataclass(frozen=True, slots=True)
class SegmentedSettings:
    """``[tracer.team.segmented]``: the limits of a trace cut into tiles, and how it is cut.

    The limits grow with the tiles: a fixed part, for the brief and the final check, and a
    part for each tile (data-model.md section 1)."""

    budget_cap_fixed: Decimal
    budget_cap_per_tile: Decimal
    max_trace_seconds_fixed: float
    max_trace_seconds_per_tile: float
    tile_size_cells: int
    """A tile's side."""
    tile_overlap_cells: int
    """The least overlap between neighbours; below the tile's side."""

    def limits(self, tiles: int) -> TeamLimits:
        """The cap and the time limit of a trace cut into ``tiles`` tiles: the fixed part
        and one part per tile."""
        return TeamLimits(
            self.budget_cap_fixed + tiles * self.budget_cap_per_tile,
            self.max_trace_seconds_fixed + tiles * self.max_trace_seconds_per_tile,
        )


@dataclass(frozen=True, slots=True)
class TeamPhases:
    """``[tracer.team.phases]``: the texts shown as phases, each with exactly its places."""

    brief: str
    tile: str
    """With ``{tile}``, ``{tiles}`` and ``{role}``."""
    tile_alone: str
    """With ``{role}``: the text when the map is one tile."""
    again: str
    """With ``{phase}``: the text after a send-back."""
    final_check: str


@dataclass(frozen=True, slots=True)
class RoleSettings:
    """``[tracer.team.roles.<role>]`` of the walls, portals, light-sources or reviewer role."""

    name: str
    """Shown in phases and in ``by``."""
    model: str
    """``"user"`` for the model the user picked, or the id of a configured model."""
    prompt: str
    prompt_path: Path
    """The prompt's file under the prompts folder. It exists."""
    tools: tuple[str, ...]
    """The toolbox actions offered, in the order listed."""


@dataclass(frozen=True, slots=True)
class OrchestratorSettings:
    """``[tracer.team.roles.orchestrator]``: the brief, the final check, and the text the
    three placing roles are given after a send-back."""

    name: str
    model: str
    prompt_brief: str
    prompt_brief_path: Path
    prompt_final_check: str
    prompt_final_check_path: Path
    prompt_again: str
    prompt_again_path: Path
    tools_brief: tuple[str, ...]
    tools_final_check: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TeamSettings:
    """``[tracer.team]`` and its tables (orchestrated trace, data-model.md section 1)."""

    steps_per_conversation: int
    final_check_steps: int
    review_rounds: int
    hand_over_candidates: bool
    max_candidates_handed_over: int
    opening_tolerance_cells: float
    max_brief_chars: int
    close_look_px_per_cell: int
    near_miss_cells: float
    max_reason_chars: int
    feed_share_brief: int
    feed_share_final_check: int
    unsegmented: TeamLimits
    segmented: SegmentedSettings
    phases: TeamPhases
    orchestrator: OrchestratorSettings
    walls: RoleSettings
    portals: RoleSettings
    lights: RoleSettings
    reviewer: RoleSettings

    def role(self, name: RoleName) -> RoleSettings:
        """The settings of the role with this name."""
        roles: dict[RoleName, RoleSettings] = {
            "walls": self.walls,
            "portals": self.portals,
            "lights": self.lights,
            "reviewer": self.reviewer,
        }
        return roles[name]


@dataclass(frozen=True, slots=True)
class Settings:
    """The settings, checked. Nothing here can be changed after ``load``."""

    path: Path
    """The file the settings were read from, for messages."""
    agent: AgentChoice
    """Who traces. ``budget_cap``, ``step_limit``, ``max_trace_seconds`` and ``phases`` below
    govern the single agent only; every other setting here governs both."""
    team: TeamSettings
    budget_cap: Decimal
    currency: str
    step_limit: int
    max_trace_seconds: float
    max_actions_per_step: int
    max_committed_items: int
    max_feed_lines: int
    max_note_chars: int
    max_reasoning_chars: int
    model_call_timeout_seconds: float
    toolbox_call_timeout_seconds: float
    provider_retries: int
    provider_retry_pause_seconds: float
    """The pause before a provider call that was unavailable is made again."""
    output_corrections: int
    quiet_stream_seconds: float
    max_output_tokens: int
    model_image_max_px: int
    provider_reasoning: bool
    toolbox_url: str
    snap_tolerance_cells: float
    """``[toolbox].snap_tolerance``: how far from a grid line, in cells, the toolbox still
    snaps a point to it. A measured grid further than this from the corner is recorded as
    not starting there."""
    toolbox_max_output_image_px: int
    """``[toolbox].max_output_image_px``: the longer side of the largest picture the toolbox
    returns. A hand-over's picture beyond it is asked for in parts."""
    records_dir: Path
    light: LightDefaults
    portal: PortalDefaults
    phases: tuple[Phase, ...]
    """In order; never empty."""
    system_prompt_path: Path
    """``system.md`` in the prompts folder. It exists."""
    providers: tuple[ProviderSettings, ...]
    """In the order ``[workspace]`` lists its providers; one for each."""
    models: tuple[ModelSettings, ...]
    """In the order ``[workspace]`` lists its models; one for each."""
    workspace: WorkspaceSettings

    def provider(self, provider_id: str) -> ProviderSettings | None:
        """The provider with this id, or None."""
        return next((p for p in self.providers if p.id == provider_id), None)

    def model(self, model_id: str) -> ModelSettings | None:
        """The model with this id, or None."""
        return next((m for m in self.models if m.id == model_id), None)


# The file as written. Each class states each setting's type and rule; none has a default,
# except that a workspace model's description may be left out.

_STRICT: Final = ConfigDict(strict=True, extra="forbid", frozen=True)
_LENIENT: Final = ConfigDict(strict=True, extra="ignore", frozen=True)


def _decimal_text(value: object) -> Decimal:
    """Money is text such as ``"0.125"``: digits, with an optional fraction, nothing else."""
    text = value if isinstance(value, str) else ""
    digits = text.replace(".", "", 1)
    if not (digits.isascii() and digits.isdigit()) or text.endswith(".") or text.startswith("."):
        raise ValueError('must be a decimal written as text, such as "1.00"')
    return Decimal(text)


def _address(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("must be an http or https address with a host")
    return value


type _Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
type _Whole1 = Annotated[int, Field(ge=1)]
type _Whole0 = Annotated[int, Field(ge=0)]
type _Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]
type _Cap = Annotated[Decimal, BeforeValidator(_decimal_text), Field(gt=0)]
type _Price = Annotated[Decimal, BeforeValidator(_decimal_text), Field(ge=0)]
type _Address = Annotated[str, AfterValidator(_address)]


class _PricesTable(BaseModel):
    model_config = _STRICT

    input: _Price
    cached_input: _Price
    cache_write: _Price
    output: _Price


class _ModelTable(BaseModel):
    model_config = _STRICT

    provider_model: _Text
    effort: _Text
    prices: _PricesTable


class _ProviderTable(BaseModel):
    model_config = _STRICT

    adapter: _Text
    key_variable: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]


class _PhaseTable(BaseModel):
    model_config = _STRICT

    name: _Text
    prompt: _Text


class _LightTable(BaseModel):
    model_config = _STRICT

    range: _Seconds
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
    intensity: _Seconds


class _PortalTable(BaseModel):
    model_config = _STRICT

    state: PortalState


class _TeamLimitsTable(BaseModel):
    model_config = _STRICT

    budget_cap: _Cap
    max_trace_seconds: _Seconds


class _SegmentedTable(BaseModel):
    model_config = _STRICT

    budget_cap_fixed: _Cap
    budget_cap_per_tile: _Cap
    max_trace_seconds_fixed: _Seconds
    max_trace_seconds_per_tile: _Seconds
    tile_size_cells: _Whole1
    tile_overlap_cells: _Whole0


class _TeamPhasesTable(BaseModel):
    model_config = _STRICT

    brief: _Text
    tile: _Text
    tile_alone: _Text
    again: _Text
    final_check: _Text


class _RoleTable(BaseModel):
    model_config = _STRICT

    name: _Text
    model: _Text
    prompt: _Text
    tools: list[str]


class _OrchestratorTable(BaseModel):
    model_config = _STRICT

    name: _Text
    model: _Text
    prompt_brief: _Text
    prompt_final_check: _Text
    prompt_again: _Text
    tools_brief: list[str]
    tools_final_check: list[str]


class _RolesTable(BaseModel):
    model_config = _STRICT

    orchestrator: _OrchestratorTable
    walls: _RoleTable
    portals: _RoleTable
    lights: _RoleTable
    reviewer: _RoleTable


class _TeamTable(BaseModel):
    model_config = _STRICT

    steps_per_conversation: _Whole1
    final_check_steps: _Whole1
    review_rounds: _Whole1
    hand_over_candidates: bool
    max_candidates_handed_over: _Whole1
    opening_tolerance_cells: _Seconds
    max_brief_chars: _Whole1
    close_look_px_per_cell: _Whole1
    near_miss_cells: _Seconds
    max_reason_chars: _Whole1
    feed_share_brief: _Whole0
    feed_share_final_check: _Whole0
    unsegmented: _TeamLimitsTable
    segmented: _SegmentedTable
    phases: _TeamPhasesTable
    roles: _RolesTable


class _TracerTable(BaseModel):
    model_config = _STRICT

    agent: AgentChoice
    team: _TeamTable
    budget_cap: _Cap
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    step_limit: _Whole1
    max_trace_seconds: _Seconds
    max_actions_per_step: _Whole1
    max_committed_items: _Whole1
    max_feed_lines: _Whole1
    max_note_chars: _Whole1
    max_reasoning_chars: _Whole1
    model_call_timeout_seconds: _Seconds
    toolbox_call_timeout_seconds: _Seconds
    provider_retries: _Whole0
    provider_retry_pause_seconds: _Seconds
    output_corrections: _Whole0
    quiet_stream_seconds: _Seconds
    max_output_tokens: _Whole1
    model_image_max_px: _Whole1
    provider_reasoning: bool
    toolbox_url: _Address
    records_dir: _Text
    light: _LightTable
    portal: _PortalTable
    phases: Annotated[list[_PhaseTable], Field(min_length=1)]
    providers: dict[str, _ProviderTable]
    models: dict[str, _ModelTable]


class _FormatTable(BaseModel):
    model_config = _STRICT

    id: _Text
    label: _Text
    extensions: Annotated[
        list[Annotated[str, Field(pattern=r"^\.[a-z0-9]+$")]], Field(min_length=1)
    ]


class _WorkspaceModelTable(BaseModel):
    model_config = _STRICT

    id: _Text
    name: _Text
    description: _Text | None = None


class _WorkspaceProviderTable(BaseModel):
    model_config = _STRICT

    id: _Text
    name: _Text
    models: list[_WorkspaceModelTable]


class _WorkspaceTable(BaseModel):
    model_config = _STRICT

    accepted_formats: Annotated[list[_FormatTable], Field(min_length=1)]
    max_file_size_mb: Annotated[int, Field(gt=0)]
    max_columns: Annotated[int, Field(gt=0)]
    exact_fit_suggestions: Annotated[int, Field(ge=0)]
    max_zoom_percent: Annotated[int, Field(ge=100)]
    default_theme: Theme
    show_tool_calls: bool
    providers: list[_WorkspaceProviderTable]


class _ToolboxTable(BaseModel):
    model_config = _LENIENT

    max_input_image_px: Annotated[int, Field(gt=0)]
    # The toolbox's snap tolerance, its bound on the candidates one call may ask for, and its
    # largest picture. All are the toolbox's settings; the shared file states them, and they
    # are required here, so that the tracer never assumes a default the toolbox was not
    # started with.
    snap_tolerance: _Seconds
    largest_max_candidates: _Whole1
    max_output_image_px: _Whole1


class _File(BaseModel):
    model_config = _LENIENT

    toolbox: _ToolboxTable
    workspace: _WorkspaceTable
    tracer: _TracerTable


def load(
    environ: Mapping[str, str], prompts_dir: Path, adapters: Mapping[str, Collection[str]]
) -> Settings:
    """The settings of the file ``environ`` names, or ``ConfigError``.

    ``prompts_dir`` is where the prompt files and ``system.md`` are. ``adapters`` is the
    registry as this module needs it: each adapter's name and the effort levels it accepts.
    Neither is read beyond checking that the files exist, the names are known and each model's
    effort is a level of its provider's adapter.
    """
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
        file = _File.model_validate(document)
    except ValidationError as exc:
        faults = [
            _fault(error["loc"], error["type"], error["msg"], error["input"])
            for error in exc.errors()
        ]
        raise _refusal(path, faults) from exc

    tracer, workspace = file.tracer, file.workspace
    faults = list[str]()
    _unique_ids(workspace.providers, faults)
    _providers_and_models(tracer, workspace, adapters, faults)
    _prompts(tracer, prompts_dir, faults)
    _feed(tracer, faults)
    _team(tracer, workspace, file.toolbox, prompts_dir, faults)
    records_dir = Path(tracer.records_dir)
    _records(records_dir, faults)
    if faults:
        raise _refusal(path, faults)

    owner = {m.id: p.id for p in workspace.providers for m in p.models}
    return Settings(
        path=path,
        agent=tracer.agent,
        team=_team_settings(tracer.team, prompts_dir),
        budget_cap=tracer.budget_cap,
        currency=tracer.currency,
        step_limit=tracer.step_limit,
        max_trace_seconds=tracer.max_trace_seconds,
        snap_tolerance_cells=file.toolbox.snap_tolerance,
        toolbox_max_output_image_px=file.toolbox.max_output_image_px,
        max_actions_per_step=tracer.max_actions_per_step,
        max_committed_items=tracer.max_committed_items,
        max_feed_lines=tracer.max_feed_lines,
        max_note_chars=tracer.max_note_chars,
        max_reasoning_chars=tracer.max_reasoning_chars,
        model_call_timeout_seconds=tracer.model_call_timeout_seconds,
        toolbox_call_timeout_seconds=tracer.toolbox_call_timeout_seconds,
        provider_retries=tracer.provider_retries,
        provider_retry_pause_seconds=tracer.provider_retry_pause_seconds,
        output_corrections=tracer.output_corrections,
        quiet_stream_seconds=tracer.quiet_stream_seconds,
        max_output_tokens=tracer.max_output_tokens,
        model_image_max_px=tracer.model_image_max_px,
        provider_reasoning=tracer.provider_reasoning,
        toolbox_url=tracer.toolbox_url,
        records_dir=records_dir,
        light=LightDefaults(
            range=tracer.light.range, color=tracer.light.color, intensity=tracer.light.intensity
        ),
        portal=PortalDefaults(state=tracer.portal.state),
        phases=tuple(
            Phase(name=p.name, prompt=p.prompt, prompt_path=prompts_dir / p.prompt)
            for p in tracer.phases
        ),
        system_prompt_path=prompts_dir / SYSTEM_PROMPT_FILE,
        providers=tuple(
            ProviderSettings(
                id=p.id,
                adapter=tracer.providers[p.id].adapter,
                key_variable=tracer.providers[p.id].key_variable,
            )
            for p in workspace.providers
        ),
        models=tuple(
            _model(model.id, owner[model.id], tracer.models[model.id])
            for provider in workspace.providers
            for model in provider.models
        ),
        workspace=WorkspaceSettings(
            accepted_formats=tuple(
                AcceptedFormat(id=f.id, label=f.label, extensions=tuple(f.extensions))
                for f in workspace.accepted_formats
            ),
            max_file_size_mb=workspace.max_file_size_mb,
            max_columns=workspace.max_columns,
            exact_fit_suggestions=workspace.exact_fit_suggestions,
            max_zoom_percent=workspace.max_zoom_percent,
            default_theme=workspace.default_theme,
            show_tool_calls=workspace.show_tool_calls,
            providers=tuple(
                WorkspaceProvider(
                    id=p.id,
                    name=p.name,
                    models=tuple(
                        WorkspaceModel(id=m.id, name=m.name, description=m.description)
                        for m in p.models
                    ),
                )
                for p in workspace.providers
            ),
            max_input_image_px=file.toolbox.max_input_image_px,
        ),
    )


def _prices(table: _PricesTable) -> Prices:
    return Prices(
        input=table.input,
        cached_input=table.cached_input,
        cache_write=table.cache_write,
        output=table.output,
    )


def _model(model_id: str, provider_id: str, table: _ModelTable) -> ModelSettings:
    return ModelSettings(
        id=model_id,
        provider_id=provider_id,
        provider_model=table.provider_model,
        effort=table.effort,
        prices=_prices(table.prices),
    )


def _refusal(path: Path, faults: list[str]) -> ConfigError:
    return ConfigError("\n".join(f"{path}: {fault}" for fault in faults))


def _setting(location: tuple[int | str, ...]) -> str:
    """``("tracer", "phases", 0, "name")`` as ``[tracer].phases[0].name``."""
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
    shown = str(given) if isinstance(given, Decimal) else repr(given)
    reason = message.removeprefix("Value error, ").replace("Input should be", "must be")
    if kind == "too_short":
        return f"{name} must not be empty, got {shown}"
    return f"{name} {reason}, got {shown}"


def _unique_ids(providers: list[_WorkspaceProviderTable], faults: list[str]) -> None:
    """Provider ids are unique, and so are model ids: the tables are named by them."""
    provider_ids = set[str]()
    model_ids = set[str]()
    for p, provider in enumerate(providers):
        if provider.id in provider_ids:
            faults.append(
                f"[workspace].providers[{p}].id is {provider.id!r}, "
                "the id of an earlier provider: ids must be unique"
            )
        provider_ids.add(provider.id)
        for m, model in enumerate(provider.models):
            if model.id in model_ids:
                faults.append(
                    f"[workspace].providers[{p}].models[{m}].id is {model.id!r}, "
                    "the id of an earlier model: ids must be unique across all providers"
                )
            model_ids.add(model.id)


def _providers_and_models(
    tracer: _TracerTable,
    workspace: _WorkspaceTable,
    adapters: Mapping[str, Collection[str]],
    faults: list[str],
) -> None:
    """A table for each provider and model of ``[workspace]``, and for no others."""
    provider_ids = [p.id for p in workspace.providers]
    model_ids = [m.id for p in workspace.providers for m in p.models]
    for kind, wanted, held in (
        ("providers", provider_ids, tracer.providers),
        ("models", model_ids, tracer.models),
    ):
        singular = kind.removesuffix("s")
        for wanted_id in dict.fromkeys(wanted):
            if wanted_id not in held:
                faults.append(
                    f"[tracer].{kind}.{wanted_id} is missing: [workspace] lists the "
                    f"{singular} {wanted_id!r}"
                )
        for held_id in held:
            if held_id not in wanted:
                faults.append(
                    f"[tracer].{kind}.{held_id} is unknown: [workspace] lists no "
                    f"{singular} {held_id!r}"
                )
    known = ", ".join(sorted(adapters)) or "none"
    for provider_id, provider in tracer.providers.items():
        if provider.adapter not in adapters:
            faults.append(
                f"[tracer].providers.{provider_id}.adapter is {provider.adapter!r}, "
                f"not the name of an adapter (the registry holds: {known})"
            )
    _efforts(tracer, workspace, adapters, faults)


def _efforts(
    tracer: _TracerTable,
    workspace: _WorkspaceTable,
    adapters: Mapping[str, Collection[str]],
    faults: list[str],
) -> None:
    """Each model's effort is a level its provider's adapter accepts.

    A model whose table, provider table or adapter is missing or unknown is not judged here:
    that fault is already reported, and there is nothing to compare the level with.
    """
    for workspace_provider in workspace.providers:
        provider = tracer.providers.get(workspace_provider.id)
        if provider is None or provider.adapter not in adapters:
            continue
        accepted = adapters[provider.adapter]
        for workspace_model in workspace_provider.models:
            model = tracer.models.get(workspace_model.id)
            if model is not None and model.effort not in accepted:
                faults.append(
                    f"[tracer].models.{workspace_model.id}.effort is {model.effort!r}, not a "
                    f"level the adapter {provider.adapter!r} accepts: {', '.join(accepted)}"
                )


def _prompts(tracer: _TracerTable, prompts_dir: Path, faults: list[str]) -> None:
    for index, phase in enumerate(tracer.phases):
        name = f"[tracer].phases[{index}].prompt"
        if Path(phase.prompt).name != phase.prompt:
            faults.append(f"{name} is {phase.prompt!r}, which must be a file name, not a path")
        elif not (prompts_dir / phase.prompt).is_file():
            faults.append(f"{name} is {phase.prompt!r}, but {prompts_dir} has no such file")
    if not (prompts_dir / SYSTEM_PROMPT_FILE).is_file():
        faults.append(f"the system prompt {SYSTEM_PROMPT_FILE} is not a file of {prompts_dir}")


def _feed(tracer: _TracerTable, faults: list[str]) -> None:
    """Every step may produce a line for the model's call, one for its note and one for each
    action: ``step_limit * (2 + max_actions_per_step)`` lines must fit in the feed (FR-047)."""
    needed = tracer.step_limit * (2 + tracer.max_actions_per_step)
    if needed > tracer.max_feed_lines:
        faults.append(
            f"[tracer].max_feed_lines is {tracer.max_feed_lines}, less than "
            f"[tracer].step_limit * (2 + [tracer].max_actions_per_step) = "
            f"{tracer.step_limit} * (2 + {tracer.max_actions_per_step}) = {needed}"
        )


_PLACE: Final = re.compile(r"\{([^{}]*)\}")
"""A place of a phase text: ``{name}``."""

_PHASE_PLACES: Final[Mapping[str, tuple[str, ...]]] = {
    "brief": (),
    "tile": ("tile", "tiles", "role"),
    "tile_alone": ("role",),
    "again": ("phase",),
    "final_check": (),
}
"""The places each text of ``[tracer.team.phases]`` holds: each once, and no other."""


def _team(
    tracer: _TracerTable,
    workspace: _WorkspaceTable,
    toolbox: _ToolboxTable,
    prompts_dir: Path,
    faults: list[str],
) -> None:
    """The checks at start of the team's settings that one setting's own type does not hold
    (orchestrated trace, data-model.md section 1, "Checks at start")."""
    team = tracer.team
    name = "[tracer].team"
    size, overlap = team.segmented.tile_size_cells, team.segmented.tile_overlap_cells
    if overlap >= size:
        faults.append(
            f"{name}.segmented.tile_overlap_cells is {overlap}, which must be below "
            f"{name}.segmented.tile_size_cells = {size}"
        )
    shares = team.feed_share_brief + team.feed_share_final_check
    if shares >= tracer.max_feed_lines:
        faults.append(
            f"{name}.feed_share_brief + {name}.feed_share_final_check = "
            f"{team.feed_share_brief} + {team.feed_share_final_check} = {shares}, which must "
            f"be below [tracer].max_feed_lines = {tracer.max_feed_lines}"
        )
    if team.max_candidates_handed_over > toolbox.largest_max_candidates:
        faults.append(
            f"{name}.max_candidates_handed_over is {team.max_candidates_handed_over}, above "
            f"the toolbox's bound, [toolbox].largest_max_candidates = "
            f"{toolbox.largest_max_candidates}"
        )
    for key, places in _PHASE_PLACES.items():
        text: str = getattr(team.phases, key)
        found = _PLACE.findall(text)
        stray = text.count("{") != len(found) or text.count("}") != len(found)
        if stray or sorted(found) != sorted(places):
            wanted = ", ".join(f"{{{place}}}" for place in places) or "no placeholder"
            faults.append(
                f"{name}.phases.{key} is {text!r}, which must hold exactly: {wanted}"
                + (", each once" if places else "")
            )
    models = [m.id for p in workspace.providers for m in p.models]
    roles = team.roles
    for role_name in ("orchestrator", *TEAM_ROLE_ORDER):
        table: _RoleTable | _OrchestratorTable = getattr(roles, role_name)
        where = f"{name}.roles.{role_name}"
        if table.model != USER_MODEL and table.model not in models:
            faults.append(
                f'{where}.model is {table.model!r}, which must be "{USER_MODEL}" for the '
                f"model the user picked, or a model of [workspace]: {', '.join(models)}"
            )
        for key in ("prompt", "prompt_brief", "prompt_final_check", "prompt_again"):
            prompt: str | None = getattr(table, key, None)
            if prompt is not None:
                _team_prompt(f"{where}.{key}", prompt, prompts_dir, faults)
        for key in ("tools", "tools_brief", "tools_final_check"):
            tools: list[str] | None = getattr(table, key, None)
            if tools is not None:
                _team_tools(f"{where}.{key}", tools, faults)


def _team_prompt(name: str, prompt: str, prompts_dir: Path, faults: list[str]) -> None:
    """A prompt of the team is a file under the prompts folder, named from that folder."""
    given = PurePosixPath(prompt)
    if given.is_absolute() or ".." in given.parts or "\\" in prompt:
        faults.append(
            f"{name} is {prompt!r}, which must name a file under the prompts folder, "
            "from that folder"
        )
    elif not (prompts_dir / prompt).is_file():
        faults.append(f"{name} is {prompt!r}, but {prompts_dir} has no such file")


def _team_tools(name: str, tools: list[str], faults: list[str]) -> None:
    """Each entry is one of the six toolbox actions of the team, and none is listed twice."""
    for index, tool in enumerate(tools):
        if tool not in TEAM_TOOLS:
            faults.append(
                f"{name}[{index}] is {tool!r}, not a toolbox action a role may be offered: "
                f"{', '.join(TEAM_TOOLS)}"
            )
        elif tool in tools[:index]:
            faults.append(f"{name}[{index}] is {tool!r}, which the list already holds")


def _team_settings(team: _TeamTable, prompts_dir: Path) -> TeamSettings:
    def role(table: _RoleTable) -> RoleSettings:
        return RoleSettings(
            name=table.name,
            model=table.model,
            prompt=table.prompt,
            prompt_path=prompts_dir / table.prompt,
            tools=tuple(table.tools),
        )

    lead = team.roles.orchestrator
    return TeamSettings(
        steps_per_conversation=team.steps_per_conversation,
        final_check_steps=team.final_check_steps,
        review_rounds=team.review_rounds,
        hand_over_candidates=team.hand_over_candidates,
        max_candidates_handed_over=team.max_candidates_handed_over,
        opening_tolerance_cells=team.opening_tolerance_cells,
        max_brief_chars=team.max_brief_chars,
        close_look_px_per_cell=team.close_look_px_per_cell,
        near_miss_cells=team.near_miss_cells,
        max_reason_chars=team.max_reason_chars,
        feed_share_brief=team.feed_share_brief,
        feed_share_final_check=team.feed_share_final_check,
        unsegmented=TeamLimits(team.unsegmented.budget_cap, team.unsegmented.max_trace_seconds),
        segmented=SegmentedSettings(
            budget_cap_fixed=team.segmented.budget_cap_fixed,
            budget_cap_per_tile=team.segmented.budget_cap_per_tile,
            max_trace_seconds_fixed=team.segmented.max_trace_seconds_fixed,
            max_trace_seconds_per_tile=team.segmented.max_trace_seconds_per_tile,
            tile_size_cells=team.segmented.tile_size_cells,
            tile_overlap_cells=team.segmented.tile_overlap_cells,
        ),
        phases=TeamPhases(
            brief=team.phases.brief,
            tile=team.phases.tile,
            tile_alone=team.phases.tile_alone,
            again=team.phases.again,
            final_check=team.phases.final_check,
        ),
        orchestrator=OrchestratorSettings(
            name=lead.name,
            model=lead.model,
            prompt_brief=lead.prompt_brief,
            prompt_brief_path=prompts_dir / lead.prompt_brief,
            prompt_final_check=lead.prompt_final_check,
            prompt_final_check_path=prompts_dir / lead.prompt_final_check,
            prompt_again=lead.prompt_again,
            prompt_again_path=prompts_dir / lead.prompt_again,
            tools_brief=tuple(lead.tools_brief),
            tools_final_check=tuple(lead.tools_final_check),
        ),
        walls=role(team.roles.walls),
        portals=role(team.roles.portals),
        lights=role(team.roles.lights),
        reviewer=role(team.roles.reviewer),
    )


def _records(records_dir: Path, faults: list[str]) -> None:
    """The records folder exists and a file can be made in it (the file is removed again)."""
    try:
        with tempfile.TemporaryFile(dir=records_dir):
            pass
    except OSError:
        faults.append(
            f"[tracer].records_dir is {str(records_dir)!r}, not a folder that can be written"
        )
