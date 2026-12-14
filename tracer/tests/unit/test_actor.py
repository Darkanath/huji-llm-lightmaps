"""Who is acting, and the texts the user reads about it (orchestrated trace, T025; its
data-model.md section 7 and section 1, ``[tracer.team.phases]``; research R3)."""

import pytest

from tracer.config import TeamPhases
from tracer.team.actor import Actor, by_text, phase_of

NAMES = {
    "orchestrator": "The lead",
    "walls": "Wall tracer",
    "portals": "Door finder",
    "lights": "Lamp finder",
    "reviewer": "Checker",
}
PHASES = TeamPhases(
    brief="Reading",
    tile="{tile}/{tiles} {role}",
    tile_alone="Only {role}",
    again="{phase} once more",
    final_check="Checking",
)
BRIEF = Actor("orchestrator", "brief")
FINAL = Actor("orchestrator", "final_check")


def on_tile(agent: str, tile: int, round_: int = 1) -> Actor:
    return Actor(agent, "tile", tile=tile, round=round_)  # type: ignore[arg-type]  # an agent


# --- an actor is of one of three parts --------------------------------------------------------


@pytest.mark.parametrize(
    "given",
    [
        {"agent": "walls", "part": "brief"},
        {"agent": "reviewer", "part": "final_check"},
        {"agent": "orchestrator", "part": "tile", "tile": 1, "round": 1},
        {"agent": "walls", "part": "tile"},
        {"agent": "walls", "part": "tile", "tile": 1},
        {"agent": "walls", "part": "tile", "round": 1},
        {"agent": "walls", "part": "tile", "tile": 0, "round": 1},
        {"agent": "walls", "part": "tile", "tile": 1, "round": 0},
        {"agent": "orchestrator", "part": "brief", "tile": 1},
        {"agent": "orchestrator", "part": "final_check", "round": 1},
    ],
)
def test_an_actor_that_cannot_be_is_refused(given: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="actor"):
        Actor(**given)  # type: ignore[arg-type]  # the test's own values


def test_the_orchestrator_acts_in_the_brief_and_the_final_check_and_a_role_on_a_tile() -> None:
    assert (BRIEF.tile, BRIEF.round, FINAL.tile, FINAL.round) == (None, None, None, None)
    assert on_tile("reviewer", 3, 2) == Actor("reviewer", "tile", tile=3, round=2)


# --- by ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("actor", "tiles", "said"),
    [
        (on_tile("walls", 1), 1, "Wall tracer"),
        (on_tile("reviewer", 1, 2), 1, "Checker"),
        (on_tile("walls", 2), 4, "Wall tracer, tile 2"),
        (on_tile("portals", 4), 4, "Door finder, tile 4"),
        (on_tile("lights", 1), 2, "Lamp finder, tile 1"),
        (on_tile("reviewer", 3, 2), 4, "Checker, tile 3"),
        (BRIEF, 1, "The lead"),
        (BRIEF, 4, "The lead"),
        (FINAL, 4, "The lead"),
    ],
)
def test_by_is_the_roles_configured_name_and_the_tile_when_there_is_more_than_one(
    actor: Actor, tiles: int, said: str
) -> None:
    assert by_text(actor, NAMES, tiles) == said


# --- phases -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("actor", "tiles", "name", "position"),
    [
        (BRIEF, 1, "Reading", 1),
        (BRIEF, 4, "Reading", 1),
        (on_tile("walls", 1), 1, "Only Wall tracer", 2),
        (on_tile("reviewer", 1), 1, "Only Checker", 2),
        (on_tile("walls", 1), 4, "1/4 Wall tracer", 2),
        (on_tile("portals", 2), 4, "2/4 Door finder", 3),
        (on_tile("lights", 4), 4, "4/4 Lamp finder", 5),
        (FINAL, 1, "Checking", 3),
        (FINAL, 4, "Checking", 6),
    ],
)
def test_a_phase_is_named_from_the_configured_texts_at_the_position_of_its_part(
    actor: Actor, tiles: int, name: str, position: int
) -> None:
    """Positions are the brief, each tile, and the final check: tiles + 2 in all."""
    assert phase_of(actor, PHASES, NAMES, tiles) == (name, position, tiles + 2)


@pytest.mark.parametrize(
    ("actor", "tiles", "name"),
    [
        (on_tile("walls", 2, 2), 4, "2/4 Wall tracer once more"),
        (on_tile("reviewer", 2, 2), 4, "2/4 Checker once more"),
        (on_tile("portals", 1, 3), 1, "Only Door finder once more"),
    ],
)
def test_a_role_working_again_in_a_later_round_is_shown_as_such(
    actor: Actor, tiles: int, name: str
) -> None:
    assert phase_of(actor, PHASES, NAMES, tiles)[0] == name
    assert phase_of(actor, PHASES, NAMES, tiles)[1] == (actor.tile or 0) + 1


def test_a_name_that_holds_braces_is_shown_as_written() -> None:
    names = NAMES | {"walls": "{tile} {phase}"}

    assert phase_of(on_tile("walls", 2, 2), PHASES, names, 4)[0] == "2/4 {tile} {phase} once more"


def test_a_tile_beyond_the_number_of_tiles_is_refused() -> None:
    with pytest.raises(ValueError, match="tile 5 of 4"):
        phase_of(on_tile("walls", 5), PHASES, NAMES, 4)
    with pytest.raises(ValueError, match="tile 5 of 4"):
        by_text(on_tile("walls", 5), NAMES, 4)
