"""Every setting of the stand-in, read once at startup. No setting has a value in code.

The values come from the shared configuration file named by ``$LIGHTMAPS_CONFIG``
(``config/lightmaps.toml`` in the repository, mounted by Compose): all of ``[workspace]`` and
``[standin]``, and the one setting of ``[toolbox]`` the workspace shares with the toolbox,
``max_input_image_px`` (data-model.md, section 5). Other tables, and the other settings of
``[toolbox]``, belong to other services and are ignored.

``load`` refuses, with ``ConfigError`` naming the file and the setting, when the variable is
unset; the file is missing or not valid TOML; a setting is missing, has the wrong type or
breaks its rule; ``[workspace]`` or ``[standin]`` holds a setting not listed in the data
model; or ``[standin].scenario`` names no file of the scenario folder. A whole number written
as ``60.0`` or as ``"60"`` is the wrong type: nothing is converted. Every fault of the file is
reported in one error, one per line.

The scenario folder is a parameter of ``load``, not a setting and not a constant of this
module: the caller says where the scenario files are, so tests point it at their own folder.
The checks of the scenario files themselves are in ``standin.scenarios``, whose ``startup``
performs every startup check in one call.
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONFIG_VARIABLE: Final = "LIGHTMAPS_CONFIG"
"""Names the shared configuration file. It must be set: there are no defaults to fall back on."""
BYTES_PER_MEGABYTE: Final = 1_048_576
"""The megabyte of ``max_file_size_mb`` (plan.md, "Requirements this plan decides")."""
SCENARIO_SUFFIX: Final = ".json"
"""A scenario's name is its file's name without this extension."""

type Theme = Literal["dark", "light"]


class ConfigError(Exception):
    """The shared configuration cannot be used. Raised at startup, never while serving."""


@dataclass(frozen=True, slots=True)
class AcceptedFormat:
    """One image format a map may be loaded in, as the contract's ``ImageFormat`` shows it."""

    id: str
    """As written in ``accepted_formats``."""
    label: str
    """The name shown to the user: the image library's name of the format."""
    media_type: str
    extensions: tuple[str, ...]
    """Every file extension of the format, each with its dot, sorted."""


@dataclass(frozen=True, slots=True)
class Model:
    id: str
    """What a trace is started with. Unique among all models of all providers."""
    name: str
    description: str | None
    """A few words shown beside the name, or None when the file gives none."""


@dataclass(frozen=True, slots=True)
class Provider:
    id: str
    name: str
    models: tuple[Model, ...]
    """In the order the file lists them."""


@dataclass(frozen=True, slots=True)
class Config:
    """The settings, checked. Nothing here can be changed after ``load``."""

    path: Path
    """The file the settings were read from, for messages."""
    accepted_formats: tuple[AcceptedFormat, ...]
    max_file_size_mb: int
    max_columns: int
    exact_fit_suggestions: int
    max_zoom_percent: int
    default_theme: Theme
    show_tool_calls: bool
    providers: tuple[Provider, ...]
    """In the order the screen lists them."""
    max_input_image_px: int
    """``[toolbox].max_input_image_px``: the largest longer side of a map, inclusive."""
    scenario: str
    """The name of the active scenario; a file of that name is in the scenario folder."""
    duration_seconds: float
    """How long the active scenario's events are spread over."""

    @property
    def max_file_size_bytes(self) -> int:
        """The largest map file, inclusive, as the contract carries it."""
        return self.max_file_size_mb * BYTES_PER_MEGABYTE

    def model(self, model_id: str) -> tuple[Provider, Model] | None:
        """The model with this id and its provider, or None when no provider offers it."""
        for provider in self.providers:
            for model in provider.models:
                if model.id == model_id:
                    return provider, model
        return None


# The file as written. These models state each setting's type and rule; none has a default,
# except that a model's description may be left out.

_STRICT: Final = ConfigDict(strict=True, extra="forbid", frozen=True)

type _Text = Annotated[str, Field(min_length=1)]


class _ModelTable(BaseModel):
    model_config = _STRICT

    id: _Text
    name: _Text
    description: _Text | None = None


class _ProviderTable(BaseModel):
    model_config = _STRICT

    id: _Text
    name: _Text
    models: list[_ModelTable]


class _Workspace(BaseModel):
    model_config = _STRICT

    accepted_formats: Annotated[list[_Text], Field(min_length=1)]
    max_file_size_mb: Annotated[int, Field(gt=0)]
    max_columns: Annotated[int, Field(gt=0)]
    exact_fit_suggestions: Annotated[int, Field(ge=0)]
    max_zoom_percent: Annotated[int, Field(ge=100)]
    default_theme: Theme
    show_tool_calls: bool
    providers: list[_ProviderTable]


class _Standin(BaseModel):
    model_config = _STRICT

    scenario: _Text
    duration_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)]


class _Toolbox(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", frozen=True)

    max_input_image_px: Annotated[int, Field(gt=0)]


class _File(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", frozen=True)

    workspace: _Workspace
    standin: _Standin
    toolbox: _Toolbox


def load(environ: Mapping[str, str], scenario_folder: Path) -> Config:
    """The settings of the file ``environ`` names, or ``ConfigError``.

    ``scenario_folder`` is where the scenario files are; only their names are read here.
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

    faults = list[str]()
    formats = _formats(file.workspace.accepted_formats, faults)
    _unique_ids(file.workspace.providers, faults)
    _scenario_file(file.standin.scenario, scenario_folder, faults)
    if faults:
        raise _refusal(path, faults)
    return Config(
        path=path,
        accepted_formats=formats,
        max_file_size_mb=file.workspace.max_file_size_mb,
        max_columns=file.workspace.max_columns,
        exact_fit_suggestions=file.workspace.exact_fit_suggestions,
        max_zoom_percent=file.workspace.max_zoom_percent,
        default_theme=file.workspace.default_theme,
        show_tool_calls=file.workspace.show_tool_calls,
        providers=tuple(
            Provider(
                id=provider.id,
                name=provider.name,
                models=tuple(
                    Model(id=model.id, name=model.name, description=model.description)
                    for model in provider.models
                ),
            )
            for provider in file.workspace.providers
        ),
        max_input_image_px=file.toolbox.max_input_image_px,
        scenario=file.standin.scenario,
        duration_seconds=file.standin.duration_seconds,
    )


def scenario_names(scenario_folder: Path) -> list[str]:
    """The names of the scenario files in the folder, sorted. Empty when it cannot be read."""
    if not scenario_folder.is_dir():
        return []
    return sorted(
        entry.name.removesuffix(SCENARIO_SUFFIX)
        for entry in scenario_folder.iterdir()
        if entry.is_file() and entry.name.endswith(SCENARIO_SUFFIX)
    )


def _refusal(path: Path, faults: list[str]) -> ConfigError:
    return ConfigError("\n".join(f"{path}: {fault}" for fault in faults))


def _setting(location: tuple[int | str, ...]) -> str:
    """``("workspace", "providers", 0, "id")`` as ``[workspace].providers[0].id``."""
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
    return f"{name} {message.replace('Input should be', 'must be')}, got {given!r}"


def _formats(ids: list[str], faults: list[str]) -> tuple[AcceptedFormat, ...]:
    """Each accepted format with what the image library knows of it.

    A format is one the stand-in can read when the image library has a reader and a media
    type for it under that name, in capitals.
    """
    Image.init()
    extensions = Image.registered_extensions()
    formats = list[AcceptedFormat]()
    for index, format_id in enumerate(ids):
        name = f"[workspace].accepted_formats[{index}]"
        label = format_id.upper()
        if format_id != format_id.lower() or label not in Image.OPEN or label not in Image.MIME:
            readable = ", ".join(sorted(key.lower() for key in Image.OPEN if key in Image.MIME))
            faults.append(
                f"{name} is {format_id!r}, not a format the stand-in can read ({readable})"
            )
        elif format_id in ids[:index]:
            faults.append(f"{name} is {format_id!r}, which is listed twice")
        else:
            formats.append(
                AcceptedFormat(
                    id=format_id,
                    label=label,
                    media_type=Image.MIME[label],
                    extensions=tuple(
                        sorted(e for e, known in extensions.items() if known == label)
                    ),
                )
            )
    return tuple(formats)


def _unique_ids(providers: list[_ProviderTable], faults: list[str]) -> None:
    """Provider ids are unique, and so are model ids: a trace is started with a model id alone."""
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


def _scenario_file(scenario: str, scenario_folder: Path, faults: list[str]) -> None:
    names = scenario_names(scenario_folder)
    if scenario not in names:
        held = ", ".join(names) if names else "no scenario files"
        faults.append(
            f"[standin].scenario is {scenario!r}, but {scenario_folder} has no file "
            f"{scenario}{SCENARIO_SUFFIX} (it holds: {held})"
        )
