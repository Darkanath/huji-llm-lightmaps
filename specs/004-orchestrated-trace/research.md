# Research: Orchestrated Trace

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-12-13

What was read in the repository to settle the plan's choices. Nothing here needed a source
outside the repository: the feature adds no dependency and no provider, and every unknown
was a question about code that already exists. Each entry gives the decision, why, and what
else was considered.

## R1. Versions and dependencies

**Decision**: no new dependency, in any of the three projects. The versions are those of
Feature 3 (`tracer/pyproject.toml`), Feature 2 (`frontend/package.json`) and the stand-in.

**Rationale**: the team is more conversations of the kind the tracer already runs, the
contract additions are more shapes of the kind already generated, and the screen's changes
are variants of components the design system already has (`Switch`, `FeedLine`, the legend's
marks). Principle XII asks for a justification per dependency; there is none to give.

**Alternatives considered**: a multi-agent library on top of LangGraph (a supervisor
package): rejected, the order of the team is fixed (walls, portals, light sources, reviewer)
and needs no model to route it.

## R2. What a 1.0 screen does with 1.1 events, read from the code

**Read**: `frontend/src/workspace/controller.ts` (`isSupportedVersion`),
`frontend/src/trace/machine.ts`, `contracts/workspace/v1/schemas/*.json`.

- The screen accepts a backend when the major versions are equal and the backend's minor is
  not below its own. A 1.0 screen therefore accepts 1.1. Confirmed in code, as the spec says.
- Every object of both schemas accepts unknown properties. A 1.0 screen therefore validates a
  `wall_placed` that carries the new `state` field and draws it; the provisional mark is safe
  to ignore.
- An event of an unknown `type` fails the generated validator and reaches the machine as
  `invalid_event`: one "item ignored" feed line, and the trace goes on. So a 1.0 screen keeps
  removed items and old positions, exactly as the spec lists.
- `Problem.message` is documented as "the fallback for a kind it does not know". A 1.0 screen
  shows the message of the new refusal kind. The spec's assumption holds.

**Decision**: the additions are those of [contracts/workspace-1.1.0.md](contracts/workspace-1.1.0.md).
The start of a trace gains `changeable_geometry`; a backend that may change or remove items
refuses a start without it, kind `screen_too_old`, status 409 like the other refusals of a
start that is well-formed but not possible now.

**Alternatives considered**: a request header with the screen's version: rejected, the
contract carries everything in bodies and the generated client has no place for headers.
Sending the screen's version number in the start: rejected, the backend would then need a
table of which versions understand what; one statement of one capability is smaller.

## R3. Phases without a change to the screen

**Read**: `machine.ts`, case `phase_started`; `frontend/src/screen/StatusArea.tsx`.

The machine replaces the current phase with whatever `phase_started` carries, without
comparing positions; the status area shows the name and "position of total" as received and
fills the bar to the middle of the position. A phase reported again at the same position
with another name is shown correctly.

**Decision**: positions are the brief, each tile, and the final check (tiles + 2 in all).
`phase_started` is sent again, at the tile's position, each time the role at work changes.
The name is composed by the backend from configured texts: "Tile 2 of 4: walls", "Walls"
when there is one tile, "Tile 2 of 4: walls, again" after a send-back.

**Alternatives considered**: one position per role's turn: rejected, the total would not be
known when the trace starts, because a send-back adds turns.

## R4. Showing changeable geometry in the screen

**Read**: `machine.ts`, `frontend/src/screen/map/GeometryLayer.tsx`,
`frontend/src/design/components/Legend/marks.tsx`, `FeedLine.tsx`, `Feed.tsx`.

- The machine holds three append-only lists, and the layer keys each drawn item by its
  place in the list, "which never changes". Both assumptions end with this feature.
- Each drawn item is memoised on its own object.

**Decision**:

- Each item in the machine gains `state` (`provisional` or `accepted`). A change replaces
  the item's object in its list; a removal filters it out; an acceptance replaces the objects
  of the items named. Items are keyed by their identifier, so an item that did not change
  is not drawn again. A batch still copies each list at most once.
- A provisional wall or portal is drawn with a broken line, an accepted one solid, as today.
  A provisional light source is drawn hollow, an accepted one filled. The difference is in
  shape, not colour (SC-002). The legend gains one row that explains the broken line.
- The change from provisional to accepted is the change of the line itself. Nothing is
  animated, so the reduced-motion setting needs no case.
- A new feed entry kind, `change`, carries who and why for a change, a removal and an
  opened wall. It is a new variant of `FeedLine`, shown in the gallery. It is not hidden by
  the tool-call checkbox.
- A change, removal or acceptance that names an identifier the screen does not hold ends the
  trace on the screen as a lost stream does, except for identifiers the screen itself
  ignored earlier (an item outside the grid), which it remembers and passes over.

**Alternatives considered**: a colour for provisional items: rejected by the spec. A fade
when a tile is accepted: rejected, an animation over up to 2,000 items for no information
the line does not already give.

## R5. The feed at 2,000 lines

**Read**: `Feed.tsx` (every line stays in the document; lines out of view are skipped by the
browser through `content-visibility`), Feature 2's SC-007 (measured once on 5,000 lines),
`frontend/e2e/fixtures/long-feed.mjs` (2,000 items, 500 lines), `stories/performance.spec.ts`.

**Decision**: the one check of FR-065 is the existing performance test with the fixture's
feed raised from 500 to 2,000 lines, at 1280 px, with the limits of SC-019. Nothing else of
the screen is measured. The feed needs no new mechanism.

**Alternatives considered**: a windowed list: rejected unless the check fails; Feature 2
found no failure at 5,000 lines.

## R6. One graph or two

**Read**: `tracer/src/tracer/agent/graph.py`, `state.py`, `trace/run.py`.

The single agent is one LangGraph graph: `enter_phase`, `call_model`, `act`, with everything
that is not routing held by an `Agent` object. Its `call_model` and its toolbox half of `act`
are what a role's conversation needs too; its phases, commits and `finish` are not.

**Decision**: two graphs for the team, both LangGraph with typed state (Principle IV):

- the **team graph**, whose state is where the trace is (tile, round, which roles are to
  work, what was sent back) and whose nodes are `brief`, `next_tile`, `role`, `review`,
  `final_check`;
- the **conversation graph**, `call_model` and `act` in a loop, run once by a node of the
  team graph for each conversation, with its own step count.

The parts of the single agent's nodes that both need (one model call with retries, cost,
the kept call and the cap; one toolbox action with its feed line and its kept call) move to
a shared module, and the single agent's graph calls them from there. Its behaviour must not
change: its tests and its three recorded traces are the guard, and they are run before and
after the move with no edit.

**Alternatives considered**: one graph with a subgraph per role as LangGraph nodes: the same
thing with more wiring, since every role's loop is identical and differs only in prompt,
tools and model. Leaving the single agent's code untouched and copying it: rejected, two
copies of the cap and the retries would drift.

## R7. Where items live

**Read**: `trace/committed.py`, `agent/commit.py`, `export.py`, `api/routes.py` (export).

`CommittedItems` is append-only, has one adding method with one caller, and is what the
export reads.

**Decision**: a second store, `MapItems`, for the team: items with a state, the tile and
role that placed them, and a history. It has five methods that change it (place, change,
remove, open a wall, accept) and each emits exactly one event and one history entry. They
are called only by the team's action handlers, after the checks; a test scans the source for
any other caller, as Feature 3's does. The single agent keeps `CommittedItems` untouched.
The export and the counts read either through the same three properties (walls, portals,
lights).

**Rationale**: Feature 3's promise (nothing reaches the screen or the file except through
one checked door) is kept for both agents without rewriting the one that works.

## R8. Pictures with cell numbers

**Read**: `maps/images.py` (`numbered_view`: the whole image, numbers from 0 in a margin),
`agent/toolbox_actions.py` (a toolbox picture's result states its range of cells in text),
the catalogue entries of `crop_region` and `overlay_geometry` (both return the region drawn
and the scale).

**Decision**: one function, `numbered_picture`, that takes any picture, the range of cells
it shows and the confirmed grid, and adds the margin with the whole map's cell numbers.
`numbered_view` becomes a call of it for the whole map. It is applied to every picture a
model of the team is given: hand-overs and the pictures the model asks for. The sentence
that states the range in text stays as well. Grid lines are drawn on a tile's plain picture
as on Feature 3's first view; on an overlay only the margin and tick marks are added, so
that the lines do not hide the geometry.

**Enlargement**: a tile is cut with `crop_region` at scale `min(8, model_image_max_px /
longer side of the tile in pixels)`, and at least 1. A tile larger than `model_image_max_px`
(the one tile of a large unsegmented map) is reduced by the backend as Feature 3's first
view is. With the sample maps (70 px a cell) and tiles of 14 cells the scale is 2.04.

## R9. Candidate lines and placed walls in one picture (OQ-4)

**Read**: the catalogue entries of `detect_segments` (candidates with `id`, `chain_id`;
`truncated`) and `overlay_geometry` (walls, doors and lights, one colour per kind, each
labelled with its identifier).

**Decision**: the walls role's second picture is one `overlay_geometry` call for the tile:
the candidates as walls with identifiers `c1`, `c2`, ..., in the order the tool gave them,
and the walls already on the map inside the tile under their own identifiers. The text
beside it lists both with their ends, says which chain each candidate belongs to and whether
the list was cut short. `c` followed by a number is reserved: a role cannot place an item
with such an identifier, so a label in the picture is never ambiguous.

**Alternatives considered**: drawing the placed walls as the toolbox's doors to get a second
colour: rejected, the legend the tool returns would then call walls portals in a picture the
model reads. Two pictures: rejected for the first version, it doubles the image tokens of
every tile; kept in mind if real traces show confusion (OQ-4).

## R10. Opening a wall (OQ-2)

**Decision**: a pure function. Given a wall `a`–`b`, two points `p` and `q` and a tolerance:
project `p` and `q` onto the line through `a` and `b`; refuse when either is farther from
the line than the tolerance, or lies beyond an end of the wall by more than the tolerance;
bring a point beyond an end back to that end; refuse when the two then coincide. The portal
runs between the two cut points. A piece from `a` to the nearer cut point, and one from the
farther cut point to `b`, is made when its length is above zero. Every coordinate of the
result is one of `a`, `b` or a cut point, so pieces and portal share their ends exactly, bit
for bit.

The pieces are named `<wall>.1` and `<wall>.2` (a further `.1` when taken); the portal's
identifier is the agent's. The pieces keep the wall's state and the tile that placed it.

**Alternatives considered**: asking the model for the pieces: this is what Feature 3's
traces did badly (walls drawn through doors) and what the spec replaces.

## R11. Cutting the map into tiles

**Decision**, per direction, with `L` the map's length, `s` the tile size and `v` the
overlap, all in cells: one tile when `L <= s`; otherwise `n = ceil((L - v) / (s - v))` tiles
of size `s`, the `i`-th starting at `round(i * (L - s) / (n - 1))`. The first starts at 0 and
the last ends at `L`. Neighbours overlap by at least `v`, because the distance between
starts is at most `s - v`. Tiles are numbered row by row from the top, left to right.

| `L`, `s`, `v` | Tiles | Starts |
|---|---|---|
| 25, 14, 3 | 2 | 0, 11 |
| 40, 14, 3 | 4 | 0, 9, 17, 26 |
| 60, 14, 3 | 6 | 0, 9, 18, 28, 37, 46 |
| 14, 14, 3 | 1 | 0 |

The settings are refused at start when `v >= s` or `s < 1`.

**Which limits apply**: the segmented cap and time limit apply when the map was cut into
more than one tile; a map that fits one tile is held to the unsegmented ones even with the
switch on, since it is the same work. The segmented limits grow with the tiles: a fixed part
and a part per tile (data-model.md section 1; changed on 2026-12-14 from one fixed pair).

## R12. Feed allowances

**Decision**: a small pure object, the feed budget. At the start: `brief_share` and
`final_share` are set aside, the rest is divided equally among the tiles (whole lines; the
remainder goes to the first tiles). A part's unused lines pass to the next part. Two kinds
of line: *droppable* (a note, a provider reasoning line, a tool call) and *kept* (a change,
a removal, an opened wall, a failed tile, the "left out" line itself). A droppable line is
sent while the part has more than one line left; after that it is counted, and when the
part ends one kept line says how many were left out. A kept line is always sent and is
counted against the part, which may go below zero; the next part then starts with less.

The hand-over's own toolbox calls are not feed lines: they are the backend's, and are in the
record.

**Check at start**: `brief_share + final_share < max_feed_lines`; the single agent's own
check (`step_limit * (2 + max_actions_per_step) <= max_feed_lines`) still holds, 480 against
2,000.

## R13. A model per role

**Read**: `adapters/registry.py` (an adapter per provider, made at start), `trace/cost.py`
(`CostMeter.add(usage, prices)` takes the prices of the call), `api/routes.py` (the start's
key check).

**Decision**: each role's settings name a model, or `"user"` for the one the user picked.
The start resolves the five and refuses with `provider_key_missing` if the provider of any
has no key. Each conversation is given its model's adapter and settings; the cost of a call
is already priced by the prices passed with it, so nothing in the meter changes. The
`completed` event names the user's model, as the contract says "the model".

## R14. Rules of Feature 3 that the team does not keep

- **Look before commit** (added during Feature 3: walls and portals are refused unless drawn
  first): not applied to the team. It existed because a committed item was final and nobody
  checked it. A placed item is now provisional, the user sees it, and a reviewer checks it.
- **`finish` only in the last phase**: the team has no phases the model moves through; a
  role ends its turn with `done`, the reviewer with `accept_tile` or `send_back`, the final
  check with `end_check`.
- **The most actions in one step**, the corrections of unusable output, the retries, the
  timeouts, the quiet-stream interval: kept, the same settings.

## R15. Testing the team offline

**Read**: `tracer/tests/replay/` (`scripted.py`: a model that answers from a hand-written
list; `mcp_stub.py`: a toolbox that answers from a table; `clock.py`; `service.py`).

**Decision**: the team is tested with the scripted model, extended so that a script is
keyed by conversation (role, tile, round) and a test fails when a conversation asks for a
turn its script does not have. The toolbox stub gains canned answers for the hand-over
calls. No real trace of the team is needed for the offline suite; one recorded team trace
(Anthropic, the tavern, unsegmented) is added after the first real trace of step 3, as a
replay from map to export, as Feature 3 has for the single agent.

## R16. What is not yet known

- Whether 20 steps per conversation and the caps fit real maps: 2.00 USD unsegmented, and
  segmented 1.00 USD plus 1.00 per tile and 300 seconds plus 360 per tile (from 2026-12-14,
  after the afternoon's provider traces; 0.60 and 180 per tile earlier that day, one fixed
  6.00 before). Set after the first
  real traces of steps 3 and 4.
- Whether models read `c12` labels reliably on a dense tile (R9, OQ-4).
- Whether a walls role handed 60 candidates uses them or is distracted by them; that is the
  comparison of User Story 6.
- Whether the reviewer, shown one picture of a whole 14-cell tile, sees enough to judge it
  without closer views; it has `crop_region` and `overlay_geometry` for that.
