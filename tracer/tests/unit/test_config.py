"""The configuration of the tracer: its settings and every check at startup (task T006).

data-model.md section 1 defines the settings and "Checks at startup". Every refusal must name
the setting at fault, and every fault of the file is reported at once, one per line. The tests
build a valid file as text, change one thing, and read the message.
"""

import dataclasses
import json
import os
import re
import tomllib
from collections.abc import Collection, Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from tracer import config
from tracer.adapters.registry import effort_levels

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED = REPOSITORY / "config" / "lightmaps.toml"
ADAPTERS: Mapping[str, Collection[str]] = {
    "alpha": ("low", "medium", "high"),
    "beta": ("low", "medium"),
}
"""What the registry would give ``load``: each adapter's name and the effort levels it accepts."""

VALID = """
[toolbox]
max_input_image_px = 4000
snap_tolerance = 0.25
largest_max_candidates = 500
max_output_image_px = 4096

[workspace]
accepted_formats = @FORMATS@
max_file_size_mb = 3
max_columns = 40
exact_fit_suggestions = 0
max_zoom_percent = 100
default_theme = "light"
show_tool_calls = false

[[workspace.providers]]
id = "first"
name = "First provider"
models = [
    { id = "first-small", name = "Small", description = "Quick" },
    { id = "first-large", name = "Large" },
]

[[workspace.providers]]
id = "second"
name = "Second provider"
models = [{ id = "second-only", name = "Only" }]

[tracer]
agent = "team"
budget_cap = "0.50"
currency = "EUR"
step_limit = 10
max_trace_seconds = 90
max_actions_per_step = 3
max_committed_items = 100
max_feed_lines = 200
max_note_chars = 80
max_reasoning_chars = 120
model_call_timeout_seconds = 20.5
toolbox_call_timeout_seconds = 5
provider_retries = 1
provider_retry_pause_seconds = 2.5
output_corrections = 0
quiet_stream_seconds = 7
max_output_tokens = 4000
model_image_max_px = 1500
provider_reasoning = true
toolbox_url = "http://toolbox:9000/mcp"
records_dir = "@RECORDS@"

[tracer.light]
range = 4.5
color = "#ffeedd"
intensity = 2

[tracer.portal]
state = "open"

[tracer.team]
steps_per_conversation = 7
final_check_steps = 9
review_rounds = 3
hand_over_candidates = false
max_candidates_handed_over = 40
opening_tolerance_cells = 0.2
max_brief_chars = 900
close_look_px_per_cell = 80
near_miss_cells = 0.2
max_reason_chars = 150
feed_share_brief = 5
feed_share_final_check = 30

[tracer.team.unsegmented]
budget_cap = "1.25"
max_trace_seconds = 300

[tracer.team.segmented]
budget_cap_fixed = "1.50"
budget_cap_per_tile = "0.75"
max_trace_seconds_fixed = 200.5
max_trace_seconds_per_tile = 250
tile_size_cells = 10
tile_overlap_cells = 2

[tracer.team.phases]
brief = "Reading"
tile = "{tile}/{tiles} {role}"
tile_alone = "Only {role}"
again = "{phase} once more"
final_check = "Checking"

[tracer.team.roles.orchestrator]
name = "The lead"
model = "first-large"
prompt_brief = "team/b.md"
prompt_final_check = "team/f.md"
prompt_again = "team/a.md"
tools_brief = []
tools_final_check = ["crop_region", "join_endpoints"]

[tracer.team.roles.walls]
name = "Wall tracer"
model = "user"
prompt = "team/w.md"
tools = ["snap_points", "crop_region", "merge_segments", "detect_segments"]

[tracer.team.roles.portals]
name = "Door finder"
model = "user"
prompt = "team/p.md"
tools = ["crop_region"]

[tracer.team.roles.lights]
name = "Lamp finder"
model = "second-only"
prompt = "team/l.md"
tools = []

[tracer.team.roles.reviewer]
name = "Checker"
model = "user"
prompt = "team/r.md"
tools = ["overlay_geometry"]

[[tracer.phases]]
name = "First phase"
prompt = "one.md"

[[tracer.phases]]
name = "Second phase"
prompt = "two.md"

[tracer.providers.first]
adapter = "alpha"
key_variable = "FIRST_KEY"

[tracer.providers.second]
adapter = "beta"
key_variable = "SECOND_KEY"

[tracer.models.first-small]
provider_model = "small-1"
effort = "low"
[tracer.models.first-small.prices]
input = "0.10"
cached_input = "0.01"
cache_write = "0.125"
output = "0.50"

[tracer.models.first-large]
provider_model = "large-1"
effort = "high"
[tracer.models.first-large.prices]
input = "2"
cached_input = "0.2"
cache_write = "2.5"
output = "10"

[tracer.models.second-only]
provider_model = "only-1"
effort = "medium"
[tracer.models.second-only.prices]
input = "1.00"
cached_input = "0.10"
cache_write = "1.00"
output = "5.00"
"""

FORMATS = (
    '[{ id = "png", label = "PNG", extensions = [".png"] },'
    ' { id = "jpeg", label = "JPG", extensions = [".jpg", ".jpeg"] }]'
)
PHASE_FILES = ("one.md", "two.md", "system.md")
TEAM_FILES = tuple(f"team/{name}.md" for name in "bfawplr")
SIX_TOOLS = (
    "crop_region",
    "overlay_geometry",
    "detect_segments",
    "snap_points",
    "merge_segments",
    "join_endpoints",
)


# Helpers: the file is text, edited by section


def span(text: str, header: str) -> tuple[int, int]:
    """Where the body of the first table named ``header`` starts and ends in ``text``."""
    marker = f"\n{header}\n"
    found = text.index(marker) + len(marker)
    following = re.search(r"^\[", text[found:], re.MULTILINE)
    return found, found + following.start() if following else len(text)


def set_value(text: str, header: str, key: str, value: str) -> str:
    start, end = span(text, header)
    body, count = re.subn(
        rf"^{re.escape(key)} = .*$", f"{key} = {value}", text[start:end], flags=re.MULTILINE
    )
    assert count == 1, f"{header} has no {key}"
    return text[:start] + body + text[end:]


def drop_value(text: str, header: str, key: str) -> str:
    start, end = span(text, header)
    body, count = re.subn(rf"^{re.escape(key)} = .*\n", "", text[start:end], flags=re.MULTILINE)
    assert count == 1, f"{header} has no {key}"
    return text[:start] + body + text[end:]


def add_line(text: str, header: str, line: str) -> str:
    start, _ = span(text, header)
    return text[:start] + line + "\n" + text[start:]


def drop_table(text: str, header: str) -> str:
    """The table ``header`` (the first of its name, if repeated), its body and its subtables."""
    start, end = span(text, header)
    prefix = header.removesuffix("]") + "."
    while text.startswith(prefix, end):
        _, end = span(text, text[end : text.index("\n", end)])
    return text[: start - len(header) - 1] + text[end:]


def drop_all_phases(text: str) -> str:
    while "[[tracer.phases]]" in text:
        text = drop_table(text, "[[tracer.phases]]")
    return text


@pytest.fixture
def prompts(tmp_path: Path) -> Path:
    folder = tmp_path / "prompts"
    folder.mkdir()
    (folder / "team").mkdir()
    for name in PHASE_FILES + TEAM_FILES:
        (folder / name).write_text("prompt\n", encoding="utf-8")
    return folder


@pytest.fixture
def records(tmp_path: Path) -> Path:
    folder = tmp_path / "records"
    folder.mkdir()
    return folder


@pytest.fixture
def text(records: Path) -> str:
    return VALID.replace("@RECORDS@", str(records)).replace("@FORMATS@", FORMATS)


def attempt(
    tmp_path: Path, prompts: Path, document: str, adapters: Mapping[str, Collection[str]] = ADAPTERS
) -> config.Settings:
    path = tmp_path / "lightmaps.toml"
    path.write_text(document, encoding="utf-8")
    return config.load({config.CONFIG_VARIABLE: str(path)}, prompts, adapters)


def refusal(
    tmp_path: Path, prompts: Path, document: str, adapters: Mapping[str, Collection[str]] = ADAPTERS
) -> str:
    with pytest.raises(config.ConfigError) as raised:
        attempt(tmp_path, prompts, document, adapters)
    message = str(raised.value)
    assert str(tmp_path / "lightmaps.toml") in message
    return message


# A file that can be used


def test_a_valid_file_gives_every_setting_as_typed(
    tmp_path: Path, prompts: Path, records: Path, text: str
) -> None:
    settings = attempt(tmp_path, prompts, text)

    assert settings.path == tmp_path / "lightmaps.toml"
    assert settings.budget_cap == Decimal("0.50")
    assert isinstance(settings.budget_cap, Decimal)
    assert settings.currency == "EUR"
    assert settings.step_limit == 10
    assert settings.max_trace_seconds == 90
    assert settings.max_actions_per_step == 3
    assert settings.max_committed_items == 100
    assert settings.max_feed_lines == 200
    assert settings.max_note_chars == 80
    assert settings.max_reasoning_chars == 120
    assert settings.model_call_timeout_seconds == 20.5
    assert settings.toolbox_call_timeout_seconds == 5
    assert settings.provider_retries == 1
    assert settings.provider_retry_pause_seconds == 2.5
    assert settings.output_corrections == 0
    assert settings.quiet_stream_seconds == 7
    assert settings.max_output_tokens == 4000
    assert settings.model_image_max_px == 1500
    assert settings.provider_reasoning is True
    assert settings.toolbox_url == "http://toolbox:9000/mcp"
    assert settings.records_dir == records
    assert (settings.light.range, settings.light.color, settings.light.intensity) == (
        4.5,
        "#ffeedd",
        2,
    )
    assert settings.portal.state == "open"


def test_phases_keep_their_order_and_their_prompt_files(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    settings = attempt(tmp_path, prompts, text)

    assert [(phase.name, phase.prompt) for phase in settings.phases] == [
        ("First phase", "one.md"),
        ("Second phase", "two.md"),
    ]
    assert [phase.prompt_path for phase in settings.phases] == [
        prompts / "one.md",
        prompts / "two.md",
    ]
    assert settings.system_prompt_path == prompts / "system.md"


def test_providers_and_models_carry_their_settings(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    settings = attempt(tmp_path, prompts, text)

    assert [(p.id, p.adapter, p.key_variable) for p in settings.providers] == [
        ("first", "alpha", "FIRST_KEY"),
        ("second", "beta", "SECOND_KEY"),
    ]
    assert [m.id for m in settings.models] == ["first-small", "first-large", "second-only"]
    small = settings.models[0]
    assert (small.provider_id, small.provider_model, small.effort) == ("first", "small-1", "low")
    assert small.prices == config.Prices(
        input=Decimal("0.10"),
        cached_input=Decimal("0.01"),
        cache_write=Decimal("0.125"),
        output=Decimal("0.50"),
    )
    assert not hasattr(small, "long_context"), "a model has one set of prices and no other"
    large = settings.models[1]
    assert large.prices.input == Decimal("2")
    assert isinstance(large.prices.output, Decimal)
    assert settings.models[2].provider_id == "second"


def test_a_provider_and_a_model_are_found_by_their_id(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    settings = attempt(tmp_path, prompts, text)

    provider = settings.provider("second")
    model = settings.model("first-large")
    assert provider is not None and provider.adapter == "beta"
    assert model is not None and model.provider_model == "large-1"
    assert settings.provider("nothing") is None
    assert settings.model("nothing") is None


def test_workspace_and_the_image_limit_are_read_unchanged(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    workspace = attempt(tmp_path, prompts, text).workspace

    assert [(f.id, f.label, f.extensions) for f in workspace.accepted_formats] == [
        ("png", "PNG", (".png",)),
        ("jpeg", "JPG", (".jpg", ".jpeg")),
    ]
    assert workspace.max_file_size_mb == 3
    assert workspace.max_file_size_bytes == 3 * 1_048_576
    assert workspace.max_columns == 40
    assert workspace.exact_fit_suggestions == 0
    assert workspace.max_zoom_percent == 100
    assert workspace.default_theme == "light"
    assert workspace.show_tool_calls is False
    assert [p.id for p in workspace.providers] == ["first", "second"]
    assert [m.id for m in workspace.providers[0].models] == ["first-small", "first-large"]
    assert workspace.providers[0].models[0].description == "Quick"
    assert workspace.providers[0].models[1].description is None
    assert workspace.providers[0].name == "First provider"
    assert workspace.max_input_image_px == 4000


def test_the_settings_cannot_be_changed(tmp_path: Path, prompts: Path, text: str) -> None:
    settings = attempt(tmp_path, prompts, text)

    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.step_limit = 1  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.models[0].prices.input = Decimal(1)  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(settings.phases, tuple)
    assert isinstance(settings.providers, tuple)
    assert isinstance(settings.models, tuple)


def test_zero_is_accepted_where_the_table_says_zero_or_more(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    text = set_value(text, "[tracer]", "provider_retries", "0")
    text = set_value(text, "[tracer.models.first-large.prices]", "cached_input", '"0"')

    settings = attempt(tmp_path, prompts, text)

    assert settings.provider_retries == 0
    assert settings.models[1].prices.cached_input == Decimal(0)


def test_a_key_in_the_environment_is_not_read(tmp_path: Path, prompts: Path, text: str) -> None:
    path = tmp_path / "lightmaps.toml"
    path.write_text(text, encoding="utf-8")
    environ = {config.CONFIG_VARIABLE: str(path), "FIRST_KEY": "sk-the-secret"}

    settings = config.load(environ, prompts, ADAPTERS)

    assert "sk-the-secret" not in repr(settings)


def test_the_committed_file_loads_and_agrees_with_the_workspace(
    tmp_path: Path, prompts: Path, records: Path
) -> None:
    """Loaded as the service loads it: with the registry's own adapters and effort levels."""
    document = COMMITTED.read_text(encoding="utf-8")
    raw = tomllib.loads(document)["tracer"]
    for phase in raw["phases"]:
        (prompts / phase["prompt"]).write_text("prompt\n", encoding="utf-8")
    (prompts / "system.md").write_text("system\n", encoding="utf-8")
    for table in raw["team"]["roles"].values():
        for setting, value in table.items():
            if setting.startswith("prompt"):
                (prompts / value).write_text("prompt\n", encoding="utf-8")
    document = document.replace('records_dir = "/records"', f'records_dir = "{records}"')
    assert str(records) in document

    settings = attempt(tmp_path, prompts, document, effort_levels())

    workspace_models = [m.id for p in settings.workspace.providers for m in p.models]
    assert len(settings.models) == 8
    assert sorted(m.id for m in settings.models) == sorted(workspace_models)
    assert [p.id for p in settings.providers] == [p.id for p in settings.workspace.providers]
    assert len(settings.providers) == 3
    assert settings.budget_cap == Decimal("1.00")
    assert settings.currency == "USD"
    assert settings.phases[0].name == "Reading the map"
    assert settings.workspace.max_columns == 60
    assert settings.workspace.max_input_image_px == 8192
    assert "long_context" not in document
    assert settings.max_trace_seconds == 600, "ten minutes (FR-086)"
    assert settings.provider_retry_pause_seconds == 5
    assert len(settings.phases) == 5
    assert settings.step_limit == 80
    assert settings.max_actions_per_step == 4
    # The startup rule (FR-047): a step is at most a reasoning line, a note and its actions.
    most_feed_lines = settings.step_limit * (2 + settings.max_actions_per_step)
    assert most_feed_lines == 480 and most_feed_lines <= settings.max_feed_lines == 2000


# The file itself


def test_an_unset_variable_is_refused(prompts: Path) -> None:
    with pytest.raises(config.ConfigError, match=config.CONFIG_VARIABLE):
        config.load({}, prompts, ADAPTERS)
    with pytest.raises(config.ConfigError, match=config.CONFIG_VARIABLE):
        config.load({config.CONFIG_VARIABLE: "  "}, prompts, ADAPTERS)


def test_a_file_that_cannot_be_read_is_refused(tmp_path: Path, prompts: Path) -> None:
    missing = tmp_path / "absent.toml"

    with pytest.raises(config.ConfigError, match=r"absent\.toml.*cannot be read"):
        config.load({config.CONFIG_VARIABLE: str(missing)}, prompts, ADAPTERS)


def test_a_file_that_is_not_toml_is_refused(tmp_path: Path, prompts: Path) -> None:
    message = refusal(tmp_path, prompts, "[tracer\nbudget_cap = ")

    assert "not valid TOML" in message


def test_a_missing_table_is_refused_by_name(tmp_path: Path, prompts: Path, text: str) -> None:
    message = refusal(tmp_path, prompts, text[: text.index("[tracer]")])

    assert "[tracer] is missing" in message


def test_every_fault_is_reported_at_once_one_per_line(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    text = set_value(text, "[tracer]", "step_limit", "0")
    text = drop_value(text, "[tracer]", "currency")
    text = set_value(text, "[workspace]", "max_columns", "0")

    lines = refusal(tmp_path, prompts, text).splitlines()

    assert len(lines) == 3
    assert all(line.startswith(str(tmp_path / "lightmaps.toml")) for line in lines)
    assert any("[tracer].step_limit" in line for line in lines)
    assert any("[tracer].currency is missing" in line for line in lines)
    assert any("[workspace].max_columns" in line for line in lines)


# Every setting: missing, unknown, wrong type, out of range

type Setting = tuple[str, str, str]
"""The header of the table, the key, and the name the refusal must show."""


def top(*names: str) -> list[Setting]:
    return [("[tracer]", name, f"[tracer].{name}") for name in names]


WHOLE_FROM_1 = top(
    "step_limit",
    "max_actions_per_step",
    "max_committed_items",
    "max_feed_lines",
    "max_note_chars",
    "max_reasoning_chars",
    "max_output_tokens",
    "model_image_max_px",
)
WHOLE_FROM_0 = top("provider_retries", "output_corrections")
NUMBER_ABOVE_0 = [
    *top(
        "max_trace_seconds",
        "model_call_timeout_seconds",
        "toolbox_call_timeout_seconds",
        "provider_retry_pause_seconds",
        "quiet_stream_seconds",
    ),
    ("[tracer.light]", "range", "[tracer].light.range"),
    ("[tracer.light]", "intensity", "[tracer].light.intensity"),
]
TOP_LEVEL = top(
    "budget_cap",
    "currency",
    "step_limit",
    "max_trace_seconds",
    "max_actions_per_step",
    "max_committed_items",
    "max_feed_lines",
    "max_note_chars",
    "max_reasoning_chars",
    "model_call_timeout_seconds",
    "toolbox_call_timeout_seconds",
    "provider_retries",
    "provider_retry_pause_seconds",
    "output_corrections",
    "quiet_stream_seconds",
    "max_output_tokens",
    "model_image_max_px",
    "provider_reasoning",
    "toolbox_url",
    "records_dir",
)
EXPORT = [
    ("[tracer.light]", "range", "[tracer].light.range"),
    ("[tracer.light]", "color", "[tracer].light.color"),
    ("[tracer.light]", "intensity", "[tracer].light.intensity"),
    ("[tracer.portal]", "state", "[tracer].portal.state"),
]
PHASE = [
    ("[[tracer.phases]]", "name", "[tracer].phases[0].name"),
    ("[[tracer.phases]]", "prompt", "[tracer].phases[0].prompt"),
]
PROVIDER = [
    ("[tracer.providers.first]", "adapter", "[tracer].providers.first.adapter"),
    ("[tracer.providers.first]", "key_variable", "[tracer].providers.first.key_variable"),
]
MODEL = [
    ("[tracer.models.first-small]", "provider_model", "[tracer].models.first-small.provider_model"),
    ("[tracer.models.first-small]", "effort", "[tracer].models.first-small.effort"),
]
PRICE_KEYS = ("input", "cached_input", "cache_write", "output")
PRICES = [
    (
        "[tracer.models.first-small.prices]",
        key,
        f"[tracer].models.first-small.prices.{key}",
    )
    for key in PRICE_KEYS
]
OTHERS = [
    ("[toolbox]", "max_input_image_px", "[toolbox].max_input_image_px"),
    ("[toolbox]", "snap_tolerance", "[toolbox].snap_tolerance"),
    ("[toolbox]", "largest_max_candidates", "[toolbox].largest_max_candidates"),
    ("[toolbox]", "max_output_image_px", "[toolbox].max_output_image_px"),
    *(
        ("[workspace]", key, f"[workspace].{key}")
        for key in (
            "accepted_formats",
            "max_file_size_mb",
            "max_columns",
            "exact_fit_suggestions",
            "max_zoom_percent",
            "default_theme",
            "show_tool_calls",
        )
    ),
]
EVERY_SETTING = [
    *TOP_LEVEL,
    *EXPORT,
    *PHASE,
    *PROVIDER,
    *MODEL,
    *PRICES,
    *OTHERS,
]


def with_values(settings: list[Setting], values: list[str]) -> list[tuple[Setting, str]]:
    return [(setting, value) for setting in settings for value in values]


def ids(settings: list[tuple[Setting, str]]) -> list[str]:
    return [f"{setting[2]}={value}" for setting, value in settings]


@pytest.mark.parametrize("setting", EVERY_SETTING, ids=[s[2] for s in EVERY_SETTING])
def test_a_missing_setting_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, setting: Setting
) -> None:
    header, key, shown = setting

    message = refusal(tmp_path, prompts, drop_value(text, header, key))

    assert f"{shown} is missing" in message


UNKNOWN_IN = [
    ("[tracer]", "[tracer].bogus"),
    ("[tracer.light]", "[tracer].light.bogus"),
    ("[tracer.portal]", "[tracer].portal.bogus"),
    ("[[tracer.phases]]", "[tracer].phases[0].bogus"),
    ("[tracer.providers.first]", "[tracer].providers.first.bogus"),
    ("[tracer.models.first-small]", "[tracer].models.first-small.bogus"),
    ("[tracer.models.first-small.prices]", "[tracer].models.first-small.prices.bogus"),
    ("[workspace]", "[workspace].bogus"),
]


@pytest.mark.parametrize(("header", "shown"), UNKNOWN_IN, ids=[u[1] for u in UNKNOWN_IN])
def test_an_unknown_setting_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, header: str, shown: str
) -> None:
    message = refusal(tmp_path, prompts, add_line(text, header, "bogus = 1"))

    assert f"{shown} is unknown" in message


WRONG_WHOLE = ["60.0", '"60"', "true", "[]"]
WRONG_NUMBER = ['"15"', "true", "[]", "nan", "inf"]
WRONG_TEXT = ["5", "true", "[]"]
CASES_FROM_1 = with_values(WHOLE_FROM_1, ["0", "-1", *WRONG_WHOLE])
CASES_FROM_0 = with_values(WHOLE_FROM_0, ["-1", *WRONG_WHOLE])
CASES_NUMBER = with_values(NUMBER_ABOVE_0, ["0", "-1", "0.0", *WRONG_NUMBER])
CASES_MONEY = [
    *with_values(
        [top("budget_cap")[0]], ["1.00", "1", '"0"', '"0.00"', '"-1"', '"abc"', '"1e3"', '""']
    ),
    *with_values(PRICES, ["1.0", "1", '"abc"', '"-1"', '"1e3"', '""', '" 1"']),
]
CASES_TEXT = [
    *with_values(top("currency"), ['"usd"', '"US"', '"USDX"', '"US1"', '""', "5"]),
    *with_values(
        top("toolbox_url"), ['""', "5", '"toolbox:8000/mcp"', '"ftp://t/mcp"', '"http://"']
    ),
    *with_values(top("records_dir"), ['""', "5", "true"]),
    *with_values(top("provider_reasoning"), ['"false"', "0", "1", "[]"]),
    *with_values([EXPORT[1]], ['"white"', '"#fff"', '"#ggg000"', '"ffffff"', "5"]),
    *with_values([EXPORT[3]], ['"half"', '"Closed"', "true", "0"]),
    *with_values([PHASE[0]], ['""', '"   "', *WRONG_TEXT]),
    *with_values([PHASE[1]], ['""', *WRONG_TEXT]),
    *with_values([PROVIDER[0], MODEL[0], MODEL[1]], ['""', *WRONG_TEXT]),
    *with_values([PROVIDER[1]], ['""', '"HAS SPACE"', '"1ABC"', "5"]),
    *with_values([OTHERS[0]], ["0", "-1", "8192.0", '"8192"', "true"]),
]
BAD_VALUES = [
    *CASES_FROM_1,
    *CASES_FROM_0,
    *CASES_NUMBER,
    *CASES_MONEY,
    *CASES_TEXT,
]


@pytest.mark.parametrize(("setting", "value"), BAD_VALUES, ids=ids(BAD_VALUES))
def test_a_value_of_the_wrong_type_or_out_of_range_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, setting: Setting, value: str
) -> None:
    header, key, shown = setting

    message = refusal(tmp_path, prompts, set_value(text, header, key, value))

    assert any(shown in line for line in message.splitlines())


def test_a_whole_number_may_not_be_written_as_a_decimal_or_a_boolean(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    for value in ("10.0", "true"):
        message = refusal(tmp_path, prompts, set_value(text, "[tracer]", "step_limit", value))
        assert "[tracer].step_limit" in message


def test_the_workspace_settings_keep_their_rules(tmp_path: Path, prompts: Path, text: str) -> None:
    for key, value in (
        ("max_file_size_mb", "0"),
        ("max_columns", "0"),
        ("exact_fit_suggestions", "-1"),
        ("max_zoom_percent", "99"),
        ("default_theme", '"blue"'),
        ("show_tool_calls", '"yes"'),
        ("accepted_formats", "[]"),
    ):
        message = refusal(tmp_path, prompts, set_value(text, "[workspace]", key, value))
        assert f"[workspace].{key}" in message


# Checks at startup


def test_a_provider_of_the_workspace_without_a_table_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    message = refusal(tmp_path, prompts, drop_table(text, "[tracer.providers.second]"))

    assert "[tracer].providers.second is missing" in message
    assert "[workspace]" in message


def test_a_provider_table_the_workspace_does_not_list_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    extra = '\n[tracer.providers.third]\nadapter = "alpha"\nkey_variable = "THIRD_KEY"\n'

    message = refusal(tmp_path, prompts, text + extra)

    assert "[tracer].providers.third is unknown" in message


def test_an_adapter_that_is_not_in_the_registry_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    message = refusal(tmp_path, prompts, text, adapters={"alpha": ADAPTERS["alpha"]})

    assert "[tracer].providers.second.adapter" in message
    assert "beta" in message
    assert "providers.first.adapter" not in message


def test_an_effort_its_adapter_does_not_accept_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    """The level is checked at startup against what the model's adapter says it accepts."""
    message = refusal(tmp_path, prompts, text.replace('effort = "high"', 'effort = "extreme"'))

    assert "[tracer].models.first-large.effort is 'extreme'" in message
    assert "the adapter 'alpha' accepts: low, medium, high" in message
    assert "first-small" not in message


def test_an_effort_is_checked_against_the_adapter_of_its_own_provider(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    """``high`` is a level of alpha, not of beta, the adapter of the provider ``second``."""
    changed = text.replace('effort = "medium"', 'effort = "high"')

    message = refusal(tmp_path, prompts, changed)

    assert "[tracer].models.second-only.effort is 'high'" in message
    assert "the adapter 'beta' accepts: low, medium" in message


def test_an_effort_is_not_judged_when_its_adapter_is_unknown(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    message = refusal(tmp_path, prompts, text, adapters={"alpha": ADAPTERS["alpha"]})

    assert ".effort" not in message


def test_a_model_of_the_workspace_without_a_table_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    message = refusal(tmp_path, prompts, drop_table(text, "[tracer.models.second-only]"))

    assert "[tracer].models.second-only is missing" in message


def test_a_model_table_the_workspace_does_not_list_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    extra = (
        '\n[tracer.models.third]\nprovider_model = "x"\neffort = "low"\n'
        '[tracer.models.third.prices]\ninput = "1"\ncached_input = "1"\n'
        'cache_write = "1"\noutput = "1"\n'
    )

    message = refusal(tmp_path, prompts, text + extra)

    assert "[tracer].models.third is unknown" in message


def test_two_providers_or_two_models_of_the_workspace_with_one_id_are_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    same_model = text.replace('{ id = "second-only"', '{ id = "first-large"')
    same_provider = text.replace('id = "second"\n', 'id = "first"\n')

    assert "[workspace].providers[1].models[0].id" in refusal(tmp_path, prompts, same_model)
    assert "[workspace].providers[1].id" in refusal(tmp_path, prompts, same_provider)


def test_phases_that_are_empty_are_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    emptied = add_line(drop_all_phases(text), "[tracer]", "phases = []")

    message = refusal(tmp_path, prompts, emptied)

    assert "[tracer].phases" in message


def test_phases_that_are_absent_are_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    message = refusal(tmp_path, prompts, drop_all_phases(text))

    assert "[tracer].phases is missing" in message


def test_a_prompt_file_that_does_not_exist_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    (prompts / "two.md").unlink()

    message = refusal(tmp_path, prompts, text)

    assert "[tracer].phases[1].prompt" in message
    assert "two.md" in message
    assert "phases[0]" not in message


def test_a_prompt_that_names_a_path_instead_of_a_file_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    (prompts / "sub").mkdir()
    (prompts / "sub" / "one.md").write_text("x", encoding="utf-8")

    message = refusal(
        tmp_path, prompts, set_value(text, "[[tracer.phases]]", "prompt", '"sub/one.md"')
    )

    assert "[tracer].phases[0].prompt" in message


def test_a_prompt_that_is_a_folder_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    (prompts / "two.md").unlink()
    (prompts / "two.md").mkdir()

    message = refusal(tmp_path, prompts, text)

    assert "[tracer].phases[1].prompt" in message


def test_a_system_prompt_that_does_not_exist_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    (prompts / "system.md").unlink()

    message = refusal(tmp_path, prompts, text)

    assert "system.md" in message


def test_a_prompts_folder_that_does_not_exist_is_refused(tmp_path: Path, text: str) -> None:
    message = refusal(tmp_path, tmp_path / "nowhere", text)

    assert "system.md" in message
    assert "[tracer].phases[0].prompt" in message


def test_a_feed_that_could_overflow_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    # 10 steps * (2 + 3 actions) = 50 lines
    ok = set_value(text, "[tracer]", "max_feed_lines", "50")
    assert attempt(tmp_path, prompts, ok).max_feed_lines == 50

    message = refusal(tmp_path, prompts, set_value(text, "[tracer]", "max_feed_lines", "49"))

    assert "[tracer].max_feed_lines" in message
    assert "[tracer].step_limit" in message
    assert "[tracer].max_actions_per_step" in message


def test_the_feed_check_uses_the_files_own_values(tmp_path: Path, prompts: Path, text: str) -> None:
    text = set_value(text, "[tracer]", "step_limit", "60")
    text = set_value(text, "[tracer]", "max_actions_per_step", "4")
    text = set_value(text, "[tracer]", "max_feed_lines", "360")
    assert attempt(tmp_path, prompts, text).step_limit == 60

    message = refusal(tmp_path, prompts, set_value(text, "[tracer]", "max_feed_lines", "359"))

    assert "60" in message and "359" in message


def test_a_records_folder_that_does_not_exist_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    missing = tmp_path / "nowhere"

    message = refusal(tmp_path, prompts, set_value(text, "[tracer]", "records_dir", f'"{missing}"'))

    assert "[tracer].records_dir" in message
    assert str(missing) in message


def test_a_records_path_that_is_a_file_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    a_file = tmp_path / "file.txt"
    a_file.write_text("x", encoding="utf-8")

    message = refusal(tmp_path, prompts, set_value(text, "[tracer]", "records_dir", f'"{a_file}"'))

    assert "[tracer].records_dir" in message


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write to any folder")
def test_a_records_folder_that_cannot_be_written_is_refused(
    tmp_path: Path, prompts: Path, records: Path, text: str
) -> None:
    records.chmod(0o500)
    try:
        message = refusal(tmp_path, prompts, text)
    finally:
        records.chmod(0o700)

    assert "[tracer].records_dir" in message


def test_checking_the_records_folder_leaves_nothing_in_it(
    tmp_path: Path, prompts: Path, records: Path, text: str
) -> None:
    attempt(tmp_path, prompts, text)

    assert list(records.iterdir()) == []


def test_prices_above_a_threshold_are_no_setting(tmp_path: Path, prompts: Path, text: str) -> None:
    """Cost is an estimate from one set of prices; a setting that is not applied does not exist."""
    table = (
        '[tracer.models.first-small.long_context]\nabove_input_tokens = 100000\ninput = "0.50"\n'
    )

    message = refusal(tmp_path, prompts, text + "\n" + table)

    assert "[tracer].models.first-small.long_context is unknown" in message


# --- the toolbox's snap tolerance (T021: the grid measurement's offset_from_corner) ------------


def test_the_snap_tolerance_left_out_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    """The toolbox's own setting, read from its table and required there: the tracer has no
    default for it, so it never assumes a value the toolbox was not started with."""
    without = text.replace("snap_tolerance = 0.25\n", "")
    assert without != text

    assert "[toolbox].snap_tolerance" in refusal(tmp_path, prompts, without)


def test_no_default_for_the_snap_tolerance_is_in_the_tracers_source() -> None:
    fixed = (REPOSITORY / "tracer/src/tracer/fixed.py").read_text("utf-8")
    config = (REPOSITORY / "tracer/src/tracer/config.py").read_text("utf-8")

    assert "SNAP_TOLERANCE" not in fixed
    assert "snap_tolerance: _Seconds\n" in config


def test_the_shipped_file_states_the_snap_tolerance_as_the_toolbox_would_default_it() -> None:
    """Stated, not commented out, with the value the toolbox's contract gives as its default:
    the file changes nothing for the toolbox by stating it."""
    shipped = tomllib.loads((REPOSITORY / "config/lightmaps.toml").read_text("utf-8"))["toolbox"]
    schema = json.loads(
        (REPOSITORY / "toolbox/contracts/schemas/snap_points.input.json").read_text("utf-8")
    )

    assert shipped["snap_tolerance"] == schema["properties"]["tolerance"]["default"] == 0.25


def test_the_snap_tolerance_is_read_from_the_toolboxs_table(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, "[toolbox]", "snap_tolerance", "0.4")

    assert attempt(tmp_path, prompts, changed).snap_tolerance_cells == 0.4


@pytest.mark.parametrize("value", ["0", "-0.25", '"0.25"', "true", "inf", "nan"])
def test_a_snap_tolerance_that_is_no_positive_number_is_refused(
    tmp_path: Path, prompts: Path, text: str, value: str
) -> None:
    changed = set_value(text, "[toolbox]", "snap_tolerance", value)

    assert "[toolbox].snap_tolerance" in refusal(tmp_path, prompts, changed)


# --- the toolbox's largest picture (a hand-over's picture drawn in parts) ------------------------


def test_the_shipped_file_states_the_two_settings_of_the_toolbox_the_tracer_reads() -> None:
    """Stated, not commented out: the tracer has no default of its own for them, and the
    values are the toolbox's own defaults."""
    shipped = tomllib.loads((REPOSITORY / "config/lightmaps.toml").read_text("utf-8"))["toolbox"]
    toolbox = (REPOSITORY / "toolbox/src/toolbox/config.py").read_text("utf-8")

    assert shipped["max_output_image_px"] == 4096
    assert shipped["largest_max_candidates"] == 500
    assert '"max_output_image_px": 4096,' in toolbox
    assert '"largest_max_candidates": 500,' in toolbox


def test_the_largest_picture_is_read_from_the_toolboxs_table(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, "[toolbox]", "max_output_image_px", "3000")

    assert attempt(tmp_path, prompts, changed).toolbox_max_output_image_px == 3000


@pytest.mark.parametrize("value", ["0", "-4096", '"4096"', "true", "4096.5"])
def test_a_largest_picture_that_is_no_positive_whole_number_is_refused(
    tmp_path: Path, prompts: Path, text: str, value: str
) -> None:
    changed = set_value(text, "[toolbox]", "max_output_image_px", value)

    assert "[toolbox].max_output_image_px" in refusal(tmp_path, prompts, changed)


# --- the team (orchestrated trace, T020; its data-model.md section 1) --------------------------

TEAM = "[tracer.team]"
UNSEGMENTED = "[tracer.team.unsegmented]"
SEGMENTED = "[tracer.team.segmented]"
TEAM_PHASES = "[tracer.team.phases]"
ROLES = ("orchestrator", "walls", "portals", "lights", "reviewer")


def role(name: str) -> str:
    return f"[tracer.team.roles.{name}]"


def named(header: str) -> str:
    """``[tracer.team.phases]`` as a refusal names it: ``[tracer].team.phases``."""
    return header if header == "[tracer]" else header.replace("[tracer.", "[tracer].")[:-1]


def test_the_team_settings_are_given_as_typed(tmp_path: Path, prompts: Path, text: str) -> None:
    settings = attempt(tmp_path, prompts, text)
    team = settings.team

    assert settings.agent == "team"
    assert team.steps_per_conversation == 7
    assert team.final_check_steps == 9
    assert team.review_rounds == 3
    assert team.hand_over_candidates is False
    assert team.max_candidates_handed_over == 40
    assert team.opening_tolerance_cells == 0.2
    assert team.max_brief_chars == 900
    assert (team.close_look_px_per_cell, team.near_miss_cells) == (80, 0.2)
    assert team.max_reason_chars == 150
    assert team.feed_share_brief == 5
    assert team.feed_share_final_check == 30
    assert team.unsegmented == config.TeamLimits(Decimal("1.25"), 300)
    assert isinstance(team.unsegmented.budget_cap, Decimal)
    segmented = team.segmented
    assert (segmented.budget_cap_fixed, segmented.budget_cap_per_tile) == (
        Decimal("1.50"),
        Decimal("0.75"),
    )
    assert isinstance(segmented.budget_cap_per_tile, Decimal)
    assert (segmented.max_trace_seconds_fixed, segmented.max_trace_seconds_per_tile) == (200.5, 250)
    # The fixed part and a part for each tile: 1.50 + 4 * 0.75, and 200.5 + 4 * 250.
    assert segmented.limits(4) == config.TeamLimits(Decimal("4.50"), 1200.5)
    assert segmented.limits(2) == config.TeamLimits(Decimal("3.00"), 700.5)
    assert segmented.limits(9) == config.TeamLimits(Decimal("8.25"), 2450.5)
    assert (team.segmented.tile_size_cells, team.segmented.tile_overlap_cells) == (10, 2)
    assert team.phases == config.TeamPhases(
        brief="Reading",
        tile="{tile}/{tiles} {role}",
        tile_alone="Only {role}",
        again="{phase} once more",
        final_check="Checking",
    )


def test_each_role_carries_its_name_its_model_its_prompt_and_its_tools(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    team = attempt(tmp_path, prompts, text).team

    assert team.walls == config.RoleSettings(
        name="Wall tracer",
        model="user",
        prompt="team/w.md",
        prompt_path=prompts / "team/w.md",
        tools=("snap_points", "crop_region", "merge_segments", "detect_segments"),
    )
    assert (team.portals.name, team.portals.tools) == ("Door finder", ("crop_region",))
    assert (team.lights.model, team.lights.tools) == ("second-only", ())
    assert (team.reviewer.name, team.reviewer.prompt_path) == ("Checker", prompts / "team/r.md")
    assert team.orchestrator == config.OrchestratorSettings(
        name="The lead",
        model="first-large",
        prompt_brief="team/b.md",
        prompt_brief_path=prompts / "team/b.md",
        prompt_final_check="team/f.md",
        prompt_final_check_path=prompts / "team/f.md",
        prompt_again="team/a.md",
        prompt_again_path=prompts / "team/a.md",
        tools_brief=(),
        tools_final_check=("crop_region", "join_endpoints"),
    )
    assert team.role("walls") is team.walls and team.role("reviewer") is team.reviewer


def test_the_single_agent_is_the_other_value_of_agent(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, "[tracer]", "agent", '"single"')

    assert attempt(tmp_path, prompts, changed).agent == "single"


@pytest.mark.parametrize("value", ['"both"', '"Team"', "true", "1"])
def test_an_agent_that_is_neither_the_team_nor_the_single_agent_is_refused(
    tmp_path: Path, prompts: Path, text: str, value: str
) -> None:
    changed = set_value(text, "[tracer]", "agent", value)

    assert "[tracer].agent" in refusal(tmp_path, prompts, changed)


def test_the_committed_file_ships_the_teams_suggested_values_and_its_prompts_exist(
    tmp_path: Path, records: Path
) -> None:
    document = COMMITTED.read_text(encoding="utf-8")
    raw = tomllib.loads(document)["tracer"]
    document = document.replace('records_dir = "/records"', f'records_dir = "{records}"')
    real_prompts = REPOSITORY / "tracer" / "prompts"

    settings = attempt(tmp_path, real_prompts, document, effort_levels())
    team = settings.team

    assert settings.agent == raw["agent"]
    assert settings.max_feed_lines == 2000
    assert (team.steps_per_conversation, team.final_check_steps, team.review_rounds) == (20, 20, 2)
    assert team.hand_over_candidates is True and team.max_candidates_handed_over == 60
    assert team.opening_tolerance_cells == 0.25
    assert (team.max_brief_chars, team.max_reason_chars) == (3000, 200)
    assert (team.close_look_px_per_cell, team.near_miss_cells) == (100, 0.15)
    assert (team.feed_share_brief, team.feed_share_final_check) == (10, 100)
    assert team.unsegmented == config.TeamLimits(Decimal("2.00"), 900)
    # 1.00 USD and 300 s, and 1.00 USD and 360 s for each tile: four tiles are 5.00 and 1740.
    assert (team.segmented.budget_cap_fixed, team.segmented.budget_cap_per_tile) == (
        Decimal("1.00"),
        Decimal("1.00"),
    )
    assert (
        team.segmented.max_trace_seconds_fixed,
        team.segmented.max_trace_seconds_per_tile,
    ) == (300, 360)
    assert team.segmented.limits(4) == config.TeamLimits(Decimal("5.00"), 1740)
    assert (team.segmented.tile_size_cells, team.segmented.tile_overlap_cells) == (14, 3)
    assert team.phases.tile == "Tile {tile} of {tiles}: {role}"
    assert team.phases.tile_alone == "{role}" and team.phases.again == "{phase}, again"
    assert team.phases.brief == "Reading the map"
    assert team.phases.final_check == "Checking the whole map"
    assert [team.role(name).name for name in ROLES[1:]] == [
        "Walls",
        "Portals",
        "Light sources",
        "Reviewer",
    ]
    assert {team.role(name).model for name in ROLES[1:]} | {team.orchestrator.model} == {"user"}
    # The table of contracts/team-actions.md, "Toolbox actions".
    assert team.orchestrator.tools_brief == ()
    assert team.orchestrator.tools_final_check == (
        "crop_region",
        "overlay_geometry",
        "detect_segments",
        "join_endpoints",
    )
    assert set(team.walls.tools) == set(SIX_TOOLS)
    for name in ("portals", "lights", "reviewer"):
        assert team.role(name).tools == ("crop_region", "overlay_geometry"), name
    for path in (
        team.orchestrator.prompt_brief_path,
        team.orchestrator.prompt_final_check_path,
        team.orchestrator.prompt_again_path,
        *(team.role(name).prompt_path for name in ROLES[1:]),
    ):
        assert path.parent == real_prompts / "team" and path.is_file(), path


TEAM_SETTINGS = [
    ("[tracer]", "agent"),
    *[
        (TEAM, key)
        for key in (
            "steps_per_conversation",
            "final_check_steps",
            "review_rounds",
            "hand_over_candidates",
            "max_candidates_handed_over",
            "opening_tolerance_cells",
            "max_brief_chars",
            "close_look_px_per_cell",
            "near_miss_cells",
            "max_reason_chars",
            "feed_share_brief",
            "feed_share_final_check",
        )
    ],
    (UNSEGMENTED, "budget_cap"),
    (UNSEGMENTED, "max_trace_seconds"),
    (SEGMENTED, "budget_cap_fixed"),
    (SEGMENTED, "budget_cap_per_tile"),
    (SEGMENTED, "max_trace_seconds_fixed"),
    (SEGMENTED, "max_trace_seconds_per_tile"),
    (SEGMENTED, "tile_size_cells"),
    (SEGMENTED, "tile_overlap_cells"),
    *[(TEAM_PHASES, key) for key in ("brief", "tile", "tile_alone", "again", "final_check")],
    *[
        (role("orchestrator"), key)
        for key in (
            "name",
            "model",
            "prompt_brief",
            "prompt_final_check",
            "prompt_again",
            "tools_brief",
            "tools_final_check",
        )
    ],
    *[(role(name), key) for name in ROLES[1:] for key in ("name", "model", "prompt", "tools")],
]


@pytest.mark.parametrize(("header", "key"), TEAM_SETTINGS)
def test_a_missing_setting_of_the_team_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, header: str, key: str
) -> None:
    """None has a default in code."""
    message = refusal(tmp_path, prompts, drop_value(text, header, key))

    assert f"{named(header)}.{key} is missing" in message


@pytest.mark.parametrize(
    "header", [TEAM, UNSEGMENTED, SEGMENTED, TEAM_PHASES, *[role(name) for name in ROLES]]
)
def test_a_missing_table_of_the_team_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, header: str
) -> None:
    message = refusal(tmp_path, prompts, drop_table(text, header))

    assert f"{named(header)} is missing" in message


@pytest.mark.parametrize(
    "header", [TEAM, UNSEGMENTED, SEGMENTED, TEAM_PHASES, role("walls"), role("orchestrator")]
)
def test_an_unknown_setting_of_the_team_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, header: str
) -> None:
    message = refusal(tmp_path, prompts, add_line(text, header, "surprise = 1"))

    assert f"{named(header)}.surprise is unknown" in message


def test_a_role_the_team_does_not_have_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    extra = text + '\n[tracer.team.roles.critic]\nname = "C"\nmodel = "user"\n'

    assert "[tracer].team.roles.critic is unknown" in refusal(tmp_path, prompts, extra)


@pytest.mark.parametrize(
    ("header", "key", "value"),
    [
        (TEAM, "steps_per_conversation", "0"),
        (TEAM, "steps_per_conversation", "2.5"),
        (TEAM, "final_check_steps", "0"),
        (TEAM, "review_rounds", "0"),
        (TEAM, "hand_over_candidates", '"yes"'),
        (TEAM, "max_candidates_handed_over", "0"),
        (TEAM, "opening_tolerance_cells", "0"),
        (TEAM, "opening_tolerance_cells", "-0.1"),
        (TEAM, "opening_tolerance_cells", "nan"),
        (TEAM, "max_brief_chars", "0"),
        (TEAM, "close_look_px_per_cell", "0"),
        (TEAM, "close_look_px_per_cell", "99.5"),
        (TEAM, "near_miss_cells", "0"),
        (TEAM, "near_miss_cells", "-0.1"),
        (TEAM, "near_miss_cells", "nan"),
        (TEAM, "max_reason_chars", "0"),
        (TEAM, "feed_share_brief", "-1"),
        (TEAM, "feed_share_final_check", "-1"),
        (UNSEGMENTED, "budget_cap", "1.25"),
        (UNSEGMENTED, "budget_cap", '"0"'),
        (UNSEGMENTED, "max_trace_seconds", "0"),
        (SEGMENTED, "budget_cap_fixed", '"free"'),
        (SEGMENTED, "budget_cap_fixed", "1.00"),
        (SEGMENTED, "budget_cap_fixed", '"0"'),
        (SEGMENTED, "budget_cap_per_tile", '"0"'),
        (SEGMENTED, "budget_cap_per_tile", '"-0.60"'),
        (SEGMENTED, "max_trace_seconds_fixed", "-5"),
        (SEGMENTED, "max_trace_seconds_fixed", "0"),
        (SEGMENTED, "max_trace_seconds_per_tile", "0"),
        (SEGMENTED, "max_trace_seconds_per_tile", "inf"),
        (SEGMENTED, "tile_size_cells", "0"),
        (SEGMENTED, "tile_size_cells", "10.5"),
        (SEGMENTED, "tile_overlap_cells", "-1"),
        (TEAM_PHASES, "brief", '" "'),
        (TEAM_PHASES, "tile", "3"),
        (role("walls"), "name", '" "'),
        (role("walls"), "model", '" "'),
        (role("walls"), "tools", '"crop_region"'),
        (role("orchestrator"), "tools_brief", "[1]"),
    ],
)
def test_a_value_of_the_team_of_the_wrong_type_or_out_of_range_is_refused_by_name(
    tmp_path: Path, prompts: Path, text: str, header: str, key: str, value: str
) -> None:
    message = refusal(tmp_path, prompts, set_value(text, header, key, value))

    assert f"{named(header)}.{key}" in message


# Checks at start, one failing start per check


@pytest.mark.parametrize("overlap", ["10", "11"])
def test_an_overlap_that_is_not_below_the_tile_size_is_refused(
    tmp_path: Path, prompts: Path, text: str, overlap: str
) -> None:
    changed = set_value(text, SEGMENTED, "tile_overlap_cells", overlap)

    message = refusal(tmp_path, prompts, changed)

    assert f"[tracer].team.segmented.tile_overlap_cells is {overlap}" in message
    assert "below [tracer].team.segmented.tile_size_cells = 10" in message


def test_an_overlap_of_zero_and_one_just_below_the_tile_size_are_accepted(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    for overlap in ("0", "9"):
        changed = set_value(text, SEGMENTED, "tile_overlap_cells", overlap)
        assert attempt(tmp_path, prompts, changed).team.segmented.tile_overlap_cells == int(overlap)


def test_feed_shares_that_leave_nothing_for_the_tiles_are_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, TEAM, "feed_share_final_check", "195")

    message = refusal(tmp_path, prompts, changed)

    assert "[tracer].team.feed_share_brief + [tracer].team.feed_share_final_check" in message
    assert "5 + 195 = 200" in message and "[tracer].max_feed_lines = 200" in message


def test_feed_shares_one_below_the_feed_are_accepted(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, TEAM, "feed_share_final_check", "194")

    assert attempt(tmp_path, prompts, changed).team.feed_share_final_check == 194


@pytest.mark.parametrize("name", ROLES)
def test_a_roles_model_that_is_not_configured_is_refused(
    tmp_path: Path, prompts: Path, text: str, name: str
) -> None:
    changed = set_value(text, role(name), "model", '"no-such-model"')

    message = refusal(tmp_path, prompts, changed)

    assert f"[tracer].team.roles.{name}.model is 'no-such-model'" in message
    assert '"user"' in message and "first-small" in message


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("orchestrator", "prompt_brief"),
        ("orchestrator", "prompt_final_check"),
        ("orchestrator", "prompt_again"),
        *[(name, "prompt") for name in ROLES[1:]],
    ],
)
def test_a_roles_prompt_file_that_does_not_exist_is_refused(
    tmp_path: Path, prompts: Path, text: str, name: str, key: str
) -> None:
    changed = set_value(text, role(name), key, '"team/missing.md"')

    message = refusal(tmp_path, prompts, changed)

    assert f"[tracer].team.roles.{name}.{key} is 'team/missing.md'" in message
    assert f"{prompts} has no such file" in message


@pytest.mark.parametrize("value", ["../outside.md", "/etc/passwd", "team/../../outside.md", "team"])
def test_a_roles_prompt_that_is_not_a_file_under_the_prompts_folder_is_refused(
    tmp_path: Path, prompts: Path, text: str, value: str
) -> None:
    (tmp_path / "outside.md").write_text("prompt\n", encoding="utf-8")
    changed = set_value(text, role("walls"), "prompt", f'"{value}"')

    assert "[tracer].team.roles.walls.prompt" in refusal(tmp_path, prompts, changed)


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("orchestrator", "tools_brief"),
        ("orchestrator", "tools_final_check"),
        *[(name, "tools") for name in ROLES[1:]],
    ],
)
def test_a_tool_that_is_not_one_of_the_six_is_refused(
    tmp_path: Path, prompts: Path, text: str, name: str, key: str
) -> None:
    changed = set_value(text, role(name), key, '["crop_region", "assemble_uvtt"]')

    message = refusal(tmp_path, prompts, changed)

    assert f"[tracer].team.roles.{name}.{key}[1] is 'assemble_uvtt'" in message
    assert ", ".join(SIX_TOOLS) in message


def test_a_tool_listed_twice_is_refused(tmp_path: Path, prompts: Path, text: str) -> None:
    changed = set_value(text, role("walls"), "tools", '["crop_region", "crop_region"]')

    message = refusal(tmp_path, prompts, changed)

    assert "[tracer].team.roles.walls.tools[1] is 'crop_region'" in message


@pytest.mark.parametrize(
    ("key", "value", "said"),
    [
        ("brief", '"Reading {tile}"', "no placeholder"),
        ("final_check", '"Checking {role}"', "no placeholder"),
        ("tile", '"Tile {tile}: {role}"', "{tile}, {tiles}, {role}"),
        ("tile", '"Tile {tile} of {tiles}: {role} {round}"', "{tile}, {tiles}, {role}"),
        ("tile_alone", '"Alone"', "{role}"),
        ("tile_alone", '"{role} on {tile}"', "{role}"),
        ("again", '"again"', "{phase}"),
        ("again", '"{phase} {role}"', "{phase}"),
        ("again", '"{phase} {phase}"', "{phase}"),
        ("tile", '"{tile} {tiles} {role} {"', "{tile}, {tiles}, {role}"),
    ],
)
def test_a_phase_text_without_exactly_its_placeholders_is_refused(
    tmp_path: Path, prompts: Path, text: str, key: str, value: str, said: str
) -> None:
    message = refusal(tmp_path, prompts, set_value(text, TEAM_PHASES, key, value))

    assert f"[tracer].team.phases.{key} is" in message and said in message


def test_more_candidates_than_the_toolbox_gives_is_refused(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    schema = json.loads(
        (REPOSITORY / "toolbox/contracts/schemas/detect_segments.input.json").read_text("utf-8")
    )
    bound = schema["properties"]["max_candidates"]["maximum"]
    assert bound == 500

    at_the_bound = set_value(text, TEAM, "max_candidates_handed_over", str(bound))
    above = set_value(text, TEAM, "max_candidates_handed_over", str(bound + 1))

    assert attempt(tmp_path, prompts, at_the_bound).team.max_candidates_handed_over == bound
    message = refusal(tmp_path, prompts, above)
    assert "[tracer].team.max_candidates_handed_over is 501" in message
    assert "[toolbox].largest_max_candidates = 500" in message


def test_the_bound_on_candidates_is_read_from_the_toolboxs_table(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    lowered = set_value(text, "[toolbox]", "largest_max_candidates", "30")

    message = refusal(tmp_path, prompts, lowered)

    assert "[tracer].team.max_candidates_handed_over is 40" in message
    assert "[toolbox].largest_max_candidates = 30" in message


def test_the_single_agents_limits_are_still_its_own(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    """``budget_cap``, ``step_limit``, ``max_trace_seconds`` and the phases of ``[tracer]``
    govern the single agent only, and are read whoever traces."""
    settings = attempt(tmp_path, prompts, text)

    assert settings.budget_cap == Decimal("0.50") != settings.team.unsegmented.budget_cap
    assert settings.max_trace_seconds == 90 != settings.team.unsegmented.max_trace_seconds
    assert len(settings.phases) == 2


def test_every_fault_of_the_team_is_reported_at_once(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    changed = set_value(text, SEGMENTED, "tile_overlap_cells", "10")
    changed = set_value(changed, role("lights"), "model", '"nobody"')
    changed = set_value(changed, TEAM_PHASES, "again", '"again"')

    message = refusal(tmp_path, prompts, changed)

    assert len(message.splitlines()) == 3


def test_the_fixed_limits_of_a_segmented_trace_are_no_longer_settings(
    tmp_path: Path, prompts: Path, text: str
) -> None:
    """``budget_cap`` and ``max_trace_seconds`` of ``[tracer.team.segmented]`` were replaced by
    a fixed part and a part for each tile: stated still, each is an unknown setting."""
    for line in ('budget_cap = "6.00"', "max_trace_seconds = 2700"):
        message = refusal(tmp_path, prompts, add_line(text, SEGMENTED, line))
        assert f"[tracer].team.segmented.{line.split(' ')[0]} is unknown" in message
