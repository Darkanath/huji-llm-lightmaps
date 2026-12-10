# Feature Specification: Agent Toolbox

**Feature Branch**: `001-agent-toolbox`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "Build the agent toolbox for VTT Lightmap Tracer: a set of deterministic tools that AI agents call while tracing walls and doors on a battlemap image. No tool in this feature uses an AI model. The users of this feature are the agents, and the developer who tests the tools directly."

## Overview

Vision models are good at recognising what is a wall or a door, and poor at exact coordinates
and arithmetic. The agent toolbox supplies the precise part: it measures, converts, cleans up
and checks geometry, so that an agent only has to choose and classify.

The toolbox contains 14 tools in four groups:

| Group    | Tool              | Identifier           | What the caller gets                                             |
|----------|-------------------|----------------------|------------------------------------------------------------------|
| Image    | Crop region       | `crop_region`        | One rectangular part of the map as an image, optionally enlarged |
| Image    | Grid overlay      | `overlay_grid`       | The map with a given grid drawn over it                          |
| Image    | Geometry overlay  | `overlay_geometry`   | The map with walls, doors and lights drawn over it, each labelled |
| Grid     | Propose grids     | `propose_grids`      | Ranked grid proposals, or a clear "no grid found"                |
| Grid     | Convert points    | `convert_points`     | Points converted between pixels and grid units, either direction |
| Grid     | Snap points       | `snap_points`        | The nearest grid intersection, cell edge or cell centre, if any  |
| Geometry | Detect segments   | `detect_segments`    | Candidate straight segments in a region; curves as linked chains |
| Geometry | Merge segments    | `merge_segments`     | Collinear, overlapping or nearly touching segments made into one |
| Geometry | Join endpoints    | `join_endpoints`     | Nearby endpoints brought together so corners have no gaps        |
| Geometry | Clip geometry     | `clip_geometry`      | Only the geometry that lies inside a rectangle                   |
| Geometry | Translate geometry | `translate_geometry` | Geometry moved between an area's coordinates and map coordinates |
| Geometry | Combine areas     | `combine_areas`      | Geometry from adjacent areas as one set, without duplicates      |
| Export   | Assemble document | `assemble_uvtt`      | A Universal VTT document built from grid, geometry and image     |
| Export   | Validate document | `validate_uvtt`      | Confirmation that a document is valid, or a list of its problems |

The identifier is the tool's name everywhere else: in the plan, the tasks, the contracts and
the tool catalogue.

**Where pixels appear.** Pixels belong to images. They appear in the image tools (the region
to crop or draw), in the definition of a grid (cell size and offset), in `convert_points`, and
in the region given to `detect_segments`. `detect_segments` is the only geometry tool that
touches pixels: it reads a region of the image and returns candidates in grid units. All
geometry from that point on is in grid units, and the tolerances for snapping, merging,
joining and combining are fractions of a cell. No geometry tool accepts a tolerance in pixels.

**Who authors the geometry.** Every wall, door (a portal in the export format) and light in an
exported document is there because an agent decided to put it there. No tool creates,
classifies or removes one on its own. `detect_segments` returns hints only: unclassified line
segments with identifiers, never labelled as walls or doors, and never written to a document.
Geometry enters a document only through `assemble_uvtt`, from walls, doors and lights the agent
supplies with explicit coordinates. Snapping, merging, joining, clipping, translating and
combining act only on items the agent has already placed, and report what they changed. No
tool detects doors or lights.

The users of this feature are the AI agents that call the tools, and the developer who runs the
tools directly to test them.

## Clarifications

### Session 2026-12-09

- Q: When the detection tool meets a curved wall edge, such as a cave wall or a round tower,
  what should it return? → A: Curves are approximated in this feature as chains: short
  straight candidates linked end to end, each with a chain identifier and its position in the
  chain; the caller sets how far a chain may stray from the true curve.
- Q: What default distances, as a fraction of one grid cell, should snapping and joining use
  when the caller does not give a tolerance? → A: Snap within 0.25 of a cell; join within
  0.10 of a cell. Defaults are fractions of a grid cell, not pixels, so they hold across map
  resolutions. The joining default also applies to merging nearly-touching segments and to
  removing duplicates between areas.
- Q: When a tool needs a default tolerance but no grid is available, what should the tool
  do? → A: Refuse. The tool returns an error when it has no cell size and no explicit
  tolerance. The fallback belongs to the agent layer: an agent always holds a cell size in
  pixels with an origin before calling any geometry tool (a visible grid is not needed;
  gridless maps are valid); the cell size carries its source (given, detected or estimated)
  and whether it is confirmed; an agent recovers from the refusal by resolving a cell size,
  never by inventing a pixel tolerance; and an estimated, unconfirmed cell size is not
  exported without confirmation or a clear flag.
- Q: When the join tool brings two nearby wall ends together at a corner, where should the
  shared point be placed? → A: Where the two walls' lines cross, if that point is within the
  tolerance of both ends; otherwise the midpoint between the ends.
- Q: Where the plan and the spec disagree, which document changes? → A: The spec is updated
  to match the plan and contracts. Geometry is in grid units only; pixels exist among the
  geometry tools only at the `detect_segments` boundary; tolerances for merge, join and snap
  are fractions of a cell and no geometry tool takes a pixel tolerance; the missing-cell-size
  refusal therefore applies to `detect_segments` alone; the snap tool takes a list of points.
- Q: What happens when the cell size is not a whole number of pixels at export? → A: The
  assemble tool refuses, because the format holds a whole number of pixels per cell. The
  agent's recovery is to round the value and have the user confirm the rounded grid before
  export. Nothing rounds silently.
- Q: How is SC-004 restated? → A: In three clauses with human-assigned map labels; "wrong"
  includes harmonics; clause (b) needs at least 20 maps and the criterion is provisional
  until then; a floor-pattern proposal is estimated and unconfirmed; 0.5 is a test criterion
  only and drives no behaviour; the 1% band is for testing only.
- Q: How should export treat a grid that is not confirmed? → A: Refuse every unconfirmed
  grid, whatever its source. An explicit request to export unconfirmed is kept, and may come
  only from the user or the run configuration, never from the agent in response to the
  refusal (enforced in the graph). On refusal the agent asks the user to confirm, showing
  cell size, origin and source. The flag, with the grid's source and confidence, appears in
  the tool result, in the agent's final message and with the exported file. The constitution
  is amended narrowly to permit this.
- Q: May the pure core import the Pydantic models? → A: Yes.
- Q: May the four sample maps be committed? → A: Yes, for testing only; they must not be
  used to train or fine-tune a model.
- Q: Who decides what geometry a document contains? → A: The agent alone. Every wall, door
  and light is created by an agent decision; no tool creates, classifies or removes one on its
  own. Detection returns unclassified hints that are never written to a document; geometry
  enters a document only from coordinates the agent supplies; the tools that change geometry
  act only on items the agent has already placed and report what they changed; no tool
  detects doors or lights (FR-065 to FR-069).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Establish and check the grid (Priority: P1)

An agent starting work on a map asks for grid proposals. It receives a ranked list, each with a
cell size, an offset and a confidence, or a clear answer that no grid was found. To check a
proposal it asks for the map with that grid drawn over it. Once a grid is settled, the agent
converts points between pixels and grid units and snaps points to the grid, instead of
calculating positions itself.

**Why this priority**: Every coordinate in the final file is in grid units derived from the
grid. If the grid is wrong, everything built on it is wrong. Nothing else in the toolbox is
useful until this works.

**Independent Test**: Run the grid tools on a sample map whose grid is known. The top proposal
matches the known grid, the overlay lines up with the map's printed grid, and points convert and
snap to the expected positions.

**Acceptance Scenarios**:

1. **Given** a map with a visible square grid, **When** the agent asks for grid proposals,
   **Then** it receives a list ranked from most to least confident, each with a cell size in
   pixels, an offset in pixels from the top-left corner, and a confidence.
2. **Given** a map with no grid, **When** the agent asks for grid proposals, **Then** it
   receives an explicit "no grid found" answer with no proposals, and this is not reported as
   an error.
3. **Given** a map and a grid, **When** the agent asks for the grid overlay, **Then** it
   receives the map image with that grid's lines drawn over it at the given cell size and
   offset.
4. **Given** a grid and a point in pixels, **When** the agent converts it to grid units and
   back, **Then** it gets the original point back.
5. **Given** points in grid units and a tolerance, **When** a grid intersection lies within
   the tolerance of a point, **Then** the agent receives that point's snapped position, what
   kind of target it snapped to and how far it moved.
6. **Given** points in grid units and a tolerance, **When** no permitted target lies within
   the tolerance of a point, **Then** the agent is told nothing was within tolerance for that
   point and it is returned unchanged.

---

### User Story 2 - Rely on every tool behaving the same way (Priority: P1)

An agent can use any tool by reading its short description, send input in a fixed documented
shape, and receive output in a fixed documented shape. When the input is wrong, the agent gets
an error that says what to correct. The developer can run any single tool against a sample map
from the command line, with no agent and no AI model, and gets the same result every time.

**Why this priority**: Agents cannot recover from tools that behave inconsistently, and the
developer cannot test agents without first trusting the tools. These rules apply to every tool,
so they have to be in place from the first one.

**Independent Test**: For each tool that exists, run it twice on the same input and compare the
outputs; send it invalid input and read the error; run it alone on a sample map with network
access disabled.

**Acceptance Scenarios**:

1. **Given** any tool and a valid input, **When** it is run twice with the same input, **Then**
   the two outputs are identical.
2. **Given** any tool, **When** it is given input with a missing, malformed or out-of-range
   value, **Then** it returns an error naming the value at fault, why it was rejected and what
   is acceptable, and returns no result.
3. **Given** any tool, **When** the agent reads its description, **Then** the description
   states what the tool does, when to use it and what it returns.
4. **Given** a sample map and no network access, **When** the developer runs any tool on its
   own, **Then** it completes and returns its normal result.
5. **Given** any tool that accepts or returns coordinates, **When** a coordinate appears in
   its input or output, **Then** it is labelled as pixels or grid units.

---

### User Story 3 - Assemble and validate the export (Priority: P2)

An agent that has a confirmed grid and a set of walls, doors and lights asks for a Universal VTT
document to be assembled from them and the original image. It then asks for the document to be
validated and receives either confirmation that it is valid or a list of specific problems.

**Why this priority**: The exported file is the product. With the grid tools and this story
alone, hand-supplied geometry can already be turned into a file a virtual tabletop accepts.

**Independent Test**: Assemble a document from a sample map, a known grid and a small
hand-written set of walls, doors and lights; validate it; import it into a virtual tabletop that
reads Universal VTT files. Then damage the document in known ways and confirm each problem is
reported.

**Acceptance Scenarios**:

1. **Given** a confirmed grid, walls, doors, lights and the original image, **When** the agent
   asks for the document to be assembled, **Then** it receives a Universal VTT document with
   all coordinates in grid units and the original image embedded unchanged.
2. **Given** a document produced by the assemble tool, **When** it is validated, **Then** it is
   confirmed valid.
3. **Given** a document with several problems, **When** it is validated, **Then** the agent
   receives every problem found, each stating where in the document it is and what is wrong.
4. **Given** a grid whose cell size is not a whole number of pixels, **When** the agent asks
   for the document to be assembled, **Then** it receives an error saying the cell size must
   be rounded and confirmed with the user first, and no document.
5. **Given** input from which no valid document can be built (for example, no grid), **When**
   the agent asks for the document to be assembled, **Then** it receives an error and no
   document.
6. **Given** a grid that is not confirmed, whatever its source, **When** the agent asks for
   the document to be assembled, **Then** it receives an error saying the grid needs the
   user's confirmation, and no document.
7. **Given** a grid that is not confirmed and an explicit request to export unconfirmed,
   **When** the document is assembled, **Then** the result is flagged as unconfirmed and
   states the grid's source and confidence, and the same is recorded in the document.

---

### User Story 4 - Look closely and check its own work (Priority: P2)

An agent that needs more detail asks for a rectangular region of the map as an image, optionally
enlarged. After proposing walls, doors and lights, it asks for the map with those items drawn
over it in distinct colours with visible identifiers, so it can see mistakes and refer to
individual items when correcting them.

**Why this priority**: Agents see small features poorly on a whole map, and they cannot verify
geometry they cannot see. This is how an agent inspects and self-corrects, but grid work and
export can be demonstrated without it.

**Independent Test**: Crop a known region of a sample map and compare it with the same region of
the original. Draw a known set of walls, doors and lights and confirm each appears in the right
place, in its kind's colour, with its identifier.

**Acceptance Scenarios**:

1. **Given** a map and a rectangle inside it, **When** the agent asks for a crop, **Then** it
   receives an image containing exactly that region.
2. **Given** a crop request with an enlargement factor, **When** the crop is returned, **Then**
   the image is enlarged by that factor and the result states the map region it covers and its
   scale.
3. **Given** a map and a set of walls, doors and lights, **When** the agent asks for the
   geometry overlay, **Then** every item is drawn at its position, walls, doors and lights are
   each in a different colour, and each item's identifier is visible next to it.
4. **Given** a geometry overlay request limited to a region, **When** the overlay is returned,
   **Then** it shows only that region and the items inside it.

---

### User Story 5 - Turn detected lines into clean walls (Priority: P3)

An agent asks for candidate straight line segments in a region. Each candidate has an
identifier, endpoints and a strength, and may lie at any angle. A curved edge, such as a cave
wall or a round tower, comes back as a chain of short candidates linked end to end, which the
agent can take or leave as a whole. Candidates are hints: none is labelled as a wall or a door,
and detection changes nothing. The agent decides which candidates are real walls or doors and
places them itself, copying their endpoints, and their identifiers if it wishes, into its own
geometry. It then has the walls it placed cleaned up: collinear pieces that overlap or nearly
touch are merged into single segments, and endpoints that lie close together are joined so
walls meet at corners.

**Why this priority**: This is what lets agents select instead of inventing coordinates, and
what makes walls light-tight. It comes after the earlier stories because an agent can still
supply endpoints by snapping to the grid without it.

**Independent Test**: Run detection on a test image containing known straight lines, diagonal
lines and curves, and confirm each is found. Feed in a hand-written set of broken, overlapping and nearly-touching segments
and confirm the cleaned result has the expected segments and no gaps within tolerance.

**Acceptance Scenarios**:

1. **Given** a region containing straight edges, **When** the agent asks for candidate
   segments, **Then** it receives a list ordered from strongest to weakest, each with an
   identifier, two endpoints and a strength.
2. **Given** a region with no edges, **When** the agent asks for candidate segments,
   **Then** it receives an empty list, and this is not reported as an error.
3. **Given** a region containing a diagonal straight edge, **When** the agent asks for
   candidate segments, **Then** the edge is returned as one candidate at its true angle.
4. **Given** a region containing a curved edge, **When** the agent asks for candidate
   segments, **Then** the edge is returned as a chain of straight candidates in which each
   one starts exactly where the previous one ends, all carrying the same chain identifier and
   their position in the chain.
5. **Given** a chain, **When** the agent compares it with the curved edge it follows,
   **Then** no part of the chain is further from the edge than the permitted deviation.
6. **Given** two collinear segments that overlap or whose ends lie within the tolerance,
   **When** they are merged, **Then** the result contains one segment covering both.
7. **Given** two segments that are close but not collinear within the tolerance, **When** they
   are merged, **Then** both remain unchanged.
8. **Given** two wall ends within the tolerance of each other, **When** endpoints are joined,
   **Then** both ends are at exactly the same position.
9. **Given** a horizontal wall and a vertical wall whose ends stop just short of a corner,
   **When** endpoints are joined, **Then** both ends are at the point where the walls' lines
   cross, and each wall is still exactly horizontal or vertical.
10. **Given** two parallel walls whose ends lie within the tolerance, **When** endpoints are
    joined, **Then** both ends are at the midpoint between them.
11. **Given** a wall end within the tolerance of the middle of another wall, **When** endpoints
    are joined, **Then** the end lies exactly on the other wall.
12. **Given** any merge or join, **When** the result is returned, **Then** it states which
    input items each output item came from.
13. **Given** no grid, **When** the agent asks for candidate segments, **Then** it receives
    an error saying a cell size must be resolved first, and no result.
14. **Given** walls in grid units and no tolerance, **When** the agent asks for segments to
    be merged or endpoints to be joined, **Then** the default fraction of a cell is used and
    no grid is needed.
15. **Given** a map and a Universal VTT document already in the store, **When** the agent asks
    for candidate segments, **Then** the document, and every other stored file, is unchanged
    byte for byte, nothing is added to the store, and no candidate is labelled as a wall, door
    or light.

---

### User Story 6 - Work area by area and combine the results (Priority: P3)

A large map is processed as several areas. An agent working on one area has geometry clipped to
that area and translated between the area's own coordinates and whole-map coordinates. When the
areas are done, their geometry is combined into one set: walls that continue across a shared
border become single walls, and items that appear in two overlapping areas appear once.

**Why this priority**: This is needed only for maps too large to process in one piece. Small
maps work end to end without it.

**Independent Test**: Split a hand-written geometry set into two overlapping areas, translate
each to its area's coordinates and back, combine them, and confirm the result equals the
original set.

**Acceptance Scenarios**:

1. **Given** geometry and a rectangle, **When** the geometry is clipped, **Then** the result
   contains only what lies inside the rectangle, with items crossing the boundary cut at the
   boundary.
2. **Given** geometry in an area's coordinates and that area's position on the map, **When**
   it is translated to whole-map coordinates and back, **Then** the original geometry is
   returned.
3. **Given** two adjacent areas with a wall that continues across their shared border,
   **When** the areas are combined, **Then** the result contains one wall spanning both.
4. **Given** two overlapping areas that both contain the same wall, door or light, **When**
   the areas are combined, **Then** the result contains it once.
5. **Given** any clip or combine, **When** the result is returned, **Then** it states which
   input items were cut, merged or removed.

---

### Edge Cases

- **Region outside the map**: a crop, overlay or detection rectangle that extends beyond
  the map, or has zero width or height, is rejected with an error that states the map's size.
- **Output too large**: an enlargement that would produce an image above the size limit is
  rejected with an error that states the largest permitted factor for that region.
- **Unreadable or oversized map**: an image that cannot be read, or exceeds the supported size,
  is rejected with an error that says which.
- **Grid that is not whole pixels**: cell sizes and offsets may be fractional; conversion,
  overlays and detection remain exact for them. Only export refuses such a grid.
- **Fractional cell size at export**: the assemble tool refuses, and its error says to round
  the cell size and confirm the rounded grid with the user. It does not round the value
  itself.
- **Ambiguous grid**: when two proposals are equally confident (for example a cell size and
  its double), both are returned and their order is the same on every run.
- **Snap tie**: when two targets are equally near, the same one is chosen on every run,
  following a documented order.
- **Chained endpoints**: when A is within tolerance of B and B of C, but A is not within
  tolerance of C, all three are joined at their average position.
- **Segments that vanish**: a segment reduced to zero length by clipping or joining is removed,
  and the result says so.
- **No cell size**: `detect_segments` called with no grid refuses, and its error tells the
  caller to resolve a cell size first. The other geometry tools work in grid units and need
  no grid.
- **Gridless map**: a map with no visible grid is processed normally once a cell size and
  origin have been given or estimated for it.
- **Unconfirmed grid at export**: assembling a document from a grid that is not confirmed is
  refused, whatever the grid's source, unless the call carries an explicit request to export
  unconfirmed. The result is then flagged, in the tool result and in the document.
- **Geometry in pixels**: geometry tools accept grid units only. Geometry offered in pixels
  is rejected, with an error saying to convert it first.
- **Duplicate identifiers**: input in which two items share an identifier is rejected.
- **Too many candidates**: when detection finds more candidates than the requested limit, the
  strongest are returned and the result states that the list was cut short and how many were
  found.
- **Closed curve**: an edge that closes on itself, such as a round tower, is returned as a
  chain whose last candidate ends exactly where its first begins.
- **Curve leaving the region**: a curved edge that runs past the region's boundary is
  returned as a chain that stops at the boundary.
- **Short chain members**: the minimum segment length applies to straight candidates and to
  a chain's total length, not to the individual members of a chain.
- **Door meets wall**: a door is never merged into a wall, even when they are collinear and
  touching.
- **Crowded overlay**: every item passed to the geometry overlay is drawn and labelled; where
  labels would overlap, the agent can request a smaller region.
- **Document that is not a Universal VTT document at all**: validation reports this as a
  single problem instead of failing.

## Requirements *(mandatory)*

### Functional Requirements

#### Rules for every tool

- **FR-001**: Every tool MUST return identical output every time it is given the same input.
- **FR-002**: Every tool MUST have a documented, fixed shape for its input and its output.
- **FR-003**: Every tool MUST reject invalid input with an error that names the value at
  fault, says why it was rejected and says what is acceptable.
- **FR-004**: Every tool MUST return either a complete result or an error. Where a result is
  intentionally limited (for example by a maximum count), the result MUST say so.
- **FR-005**: Every coordinate, length and tolerance in any input or output MUST be labelled
  as pixels or grid units, measured from an origin at the top-left of the map, with x
  increasing to the right and y increasing downward.
- **FR-058**: Geometry (walls, doors, lights, candidates, areas) MUST be exchanged in grid
  units only. Pixels MUST appear only where an image is involved: image regions, the
  definition of a grid, the conversion tool, and the region given to the detection tool.
- **FR-006**: Every tool MUST have a short description written for an agent, stating what it
  does, when to use it and what it returns.
- **FR-007**: Every tool MUST be runnable on its own by the developer against a sample map,
  with no agent, no AI model and no network access.
- **FR-008**: Tools MUST NOT call an AI model.
- **FR-009**: Every tool MUST leave the original map image unchanged.
- **FR-010**: Each tool call MUST be self-contained: its result MUST depend only on its
  input, not on earlier calls.
- **FR-011**: The feature MUST include sample maps for running the tools, including at least
  one map with a grid and one without.

#### Authorship

- **FR-065**: Every wall, door and light in an assembled document MUST come from an agent
  decision. A tool MUST NOT create, classify or remove a wall, door or light on its own.
- **FR-066**: The detection tool MUST return hints only: unclassified line segments, and
  chains of them, with identifiers. Nothing in its result may label a candidate as a wall, a
  door or a light. It MUST NOT write to the store, and MUST leave every stored document
  unchanged.
- **FR-067**: Geometry MUST enter a document only through the assemble tool, from walls, doors
  and lights the agent supplies with explicit coordinates. An agent may reuse a candidate's
  identifier for an item it places, but no tool turns a candidate into a wall or a door.
- **FR-068**: The tools that change geometry (snap, merge, join, clip, translate, combine) MUST
  act only on items or points supplied in their input, MUST NOT add an item of their own
  (every output item carries the identifier of an input item of the same kind), and MUST
  report what they changed: per point for snapping, and as provenance for the others
  (FR-037).
- **FR-069**: There MUST be no tool that detects doors or lights.

#### Configuration

- **FR-070**: No size, limit or tolerance MUST be fixed in the code. Every one, including the
  largest input and output image, the largest enlargement, every tolerance default and bound,
  the bounds on counts and list lengths, and the cell sizes the grid search looks for, MUST be
  read at startup from the shared configuration file (`config/lightmaps.toml`, named by
  `$LIGHTMAPS_CONFIG`), with the values of data-model.md "Defaults and limits" as defaults. The
  schemas the server advertises and the refusals it makes MUST follow the configured values. A
  file the toolbox cannot use MUST stop it at startup. The output rounding and the OpenCV
  thread count are not limits: they stay fixed for determinism (research.md R10). Added on
  2026-12-10 by amendment of the project owner.

#### Image tools

- **FR-012**: The crop tool MUST return the requested rectangular region of the map as an
  image.
- **FR-013**: The crop tool MUST accept an optional enlargement factor and return the region
  enlarged by it.
- **FR-014**: Every tool that returns an image MUST also state the map region the image covers
  and its scale, so a position in the returned image can be related to a position on the map.
- **FR-015**: The grid overlay tool MUST return the map with the lines of a given grid (cell
  size and offset) drawn over it, visible against both light and dark maps.
- **FR-016**: The geometry overlay tool MUST return the map with the given walls, doors and
  lights drawn at their positions, with walls, doors and lights each in a different colour.
- **FR-017**: The geometry overlay tool MUST draw each item's identifier next to it, exactly
  as supplied.
- **FR-018**: Both overlay tools MUST accept an optional region and enlargement factor, and
  then return only that region.

#### Grid tools

- **FR-019**: The grid proposal tool MUST return proposals ranked from most to least
  confident, each with a cell size in pixels, an offset in pixels from the top-left corner and
  a confidence between 0 and 1.
- **FR-020**: The grid proposal tool MUST return an explicit "no grid found" answer, distinct
  from an error, when it finds no grid.
- **FR-021**: The conversion tool MUST convert one or more points from pixels to grid units
  and from grid units to pixels for a given grid, including fractional positions.
- **FR-022**: The snap tool MUST move each of one or more points, given in grid units, to the
  nearest grid intersection, cell edge or cell centre within a given tolerance, and report
  for each the snapped position, the kind of target and the distance moved.
- **FR-023**: The snap tool MUST let the caller restrict which kinds of target are permitted.
- **FR-051**: A grid MUST be accepted from any source. A map does not need a visible grid: a
  cell size and origin given by the user or estimated for a gridless map is as valid an input
  as a detected one.
- **FR-052**: A grid MUST carry its source (given, detected or estimated) and whether it is
  confirmed. Tools MUST NOT change these two values on a grid they are given.
- **FR-060**: Every proposal from the grid proposal tool MUST be unconfirmed. A proposal MUST
  be marked detected only when the tool found drawn grid lines. A proposal found from a
  repeating pattern, such as floor tiles, MUST be marked estimated, whatever its confidence.
  When the tool cannot tell which it found, it MUST mark the proposal estimated.
- **FR-061**: Confidence MUST be used only to order proposals. No tool changes its behaviour
  at any confidence value.
- **FR-024**: The snap tool MUST report, per point, that nothing was within tolerance, and
  return that point unchanged, when no permitted target is near enough.

#### Geometry tools

- **FR-025**: The detection tool MUST return candidate straight line segments found in a
  given region, at any angle, ordered from strongest to weakest, each with an identifier, two
  endpoints and a strength between 0 and 1.
- **FR-046**: The detection tool MUST return a curved edge as a chain: straight candidates
  linked end to end, each sharing its endpoints exactly with its neighbours and carrying the
  chain's identifier and its own position in the chain. A candidate that is not part of a
  curve carries no chain identifier.
- **FR-047**: The detection tool MUST let the caller set the maximum distance a chain may
  stray from the curved edge it follows, and MUST use no more candidates than needed to stay
  within it.
- **FR-048**: A chain MUST be returned whole or not at all. The chain's strength decides its
  place in the ordering, its members are listed together in chain order, and the maximum
  number of candidates never cuts a chain part-way.
- **FR-026**: Candidate and chain identifiers MUST be unique within a result and identical
  whenever the same request is repeated.
- **FR-027**: The detection tool MUST let the caller set a minimum segment length and a
  maximum number of candidates.
- **FR-028**: The merge tool MUST combine segments that are collinear within a tolerance and
  that overlap or have ends within a tolerance of each other into single segments, and leave
  all other segments unchanged.
- **FR-029**: The join tool MUST move endpoints that lie within a tolerance of each other to
  one shared position.
- **FR-057**: For two ends, the shared position MUST be the point where the two walls' lines
  cross, when that point is within the tolerance of both ends, so that each wall keeps its
  direction. When the walls are parallel, or the crossing point is further away than the
  tolerance, the shared position MUST be the midpoint between the two ends. When three or
  more ends are joined together, the shared position MUST be their average position.
- **FR-030**: The join tool MUST move an endpoint that lies within a tolerance of another
  segment's length onto that segment.
- **FR-031**: The clip tool MUST return only the geometry inside a given rectangle, cutting
  walls and doors that cross the boundary at the boundary and removing lights outside it.
- **FR-032**: The translate tool MUST move geometry from an area's own coordinates to
  whole-map coordinates and back, given the area's position on the map.
- **FR-033**: The combine tool MUST merge geometry from two or more areas into one set in
  whole-map coordinates.
- **FR-034**: The combine tool MUST join walls that continue across a shared border into
  single walls.
- **FR-035**: The combine tool MUST keep one copy of any wall, door or light that appears in
  more than one area within a tolerance.
- **FR-036**: Geometry tools MUST accept walls, doors and lights, keep the three kinds
  distinct, and never merge an item of one kind into an item of another.
- **FR-037**: Geometry tools that change, merge, cut or remove items MUST state, for each
  output item, which input items it came from, and list any input items that were removed.
- **FR-038**: Every tolerance MUST be settable by the caller and MUST have a documented
  default.
- **FR-049**: Distance tolerances for snapping, merging, joining, combining and curve
  deviation MUST be fractions of one grid cell, both as defaults and when the caller supplies
  them, so that they mean the same on a map of any resolution. No geometry tool accepts a
  tolerance in pixels. The angle within which two segments count as collinear is in degrees.
- **FR-053**: The detection tool, which turns pixels into grid units, MUST refuse with an
  error and return no result when it is given no grid. It MUST NOT substitute a cell size of
  its own. The other geometry tools work in grid units throughout and need no grid.
- **FR-054**: That error MUST state that a cell size is missing and that the remedy is to
  resolve one (detect it, estimate it or ask the user) and call again. It MUST NOT suggest
  supplying a pixel tolerance as a way past the error.
- **FR-055**: Tool descriptions MUST present an explicit tolerance as a deliberate override
  of a default, in fractions of a cell, not as a substitute for a grid.
- **FR-050**: The default distances MUST be: 0.25 of a cell for snapping; 0.10 of a cell for
  joining endpoints, for the gap allowed when merging segments, and for treating items in two
  areas as duplicates; and 0.05 of a cell for how far a chain may stray from a curve.

#### Export tools

- **FR-039**: The assemble tool MUST build a Universal VTT document from a grid, walls,
  doors, lights and the original image.
- **FR-040**: The assembled document MUST give all coordinates in grid units derived from the
  supplied grid.
- **FR-059**: The assemble tool MUST refuse a grid whose cell size is more than 0.01 pixel
  from a whole number, because the format holds a whole number of pixels per cell and the
  image is embedded unchanged. It MUST NOT round the cell size itself. Its error MUST say
  that the remedy is to round the cell size and confirm the rounded grid with the user before
  exporting.
- **FR-041**: The assembled document MUST embed the original image unchanged.
- **FR-042**: The assemble tool MUST return either a document that passes the validate tool
  or an error; it MUST NOT return an invalid document.
- **FR-056**: The assemble tool MUST refuse any grid that is not confirmed, whatever its
  source (given, detected or estimated). Confirmed is the default and the rule. The error
  MUST say that the remedy is to ask the user to confirm the grid, showing its cell size,
  origin and source. It MUST NOT mention the option to export unconfirmed.
- **FR-062**: The assemble tool MUST accept an explicit request to export from an
  unconfirmed grid. The tool's description MUST say that this request comes only from the
  user or the run configuration, and is never an agent's own response to the refusal.
- **FR-063**: Every assembled document MUST record the grid's source, whether it was
  confirmed, and its confidence when it has one. The record MUST appear in the tool result
  and inside the document itself, so that it stays with the file wherever the file goes.
- **FR-064**: The validate tool MUST report whether the document it checked was built from an
  unconfirmed grid.
- **FR-043**: The validate tool MUST report whether a document is a valid Universal VTT
  document.
- **FR-044**: The validate tool MUST report every problem it finds, not only the first, each
  with its location in the document and a description of what is wrong.
- **FR-045**: The validate tool MUST check, in addition to the document's structure, that the
  embedded image can be read, that the stated map size agrees with the image and the grid, and
  that all geometry lies within the map.

### Key Entities

- **Map**: the original battlemap image. Has a width and height in pixels. Never modified.
- **Region / Area**: a rectangle on the map, given by its top-left corner and its size. A
  region is something to look at; an area is a region processed on its own, with its own
  coordinates measured from its top-left corner.
- **Grid**: a square grid over the map, described by cell size in pixels and offset in pixels
  from the map's top-left corner. Defines the conversion between pixels and grid units. Need
  not be visible on the map. Carries its source (given, detected or estimated) and whether it
  is confirmed.
- **Grid proposal**: a possible grid with a confidence. Unconfirmed; marked detected when
  found from drawn grid lines and estimated when found from a repeating pattern.
- **Map label**: what a person recorded about a test map before any test ran: its true cell
  size, and whether a pattern repeats at that cell size.
- **Point**: a position, labelled as pixels or grid units.
- **Snap target**: a grid intersection, a cell edge or a cell centre.
- **Candidate segment**: a detected straight line with an identifier, two endpoints and a
  strength, and, when it is part of a curve, a chain identifier and a position in the chain.
  A hint: never labelled as a wall, door or light, and never written to a document.
- **Chain**: an ordered run of candidate segments linked end to end that together follow one
  curved edge. Has an identifier and a strength. Like a candidate, it is a hint: an agent that
  takes it places walls or doors along its members itself.
- **Wall**: a straight segment that blocks light and movement, with an identifier and two
  endpoints.
- **Door**: a straight segment that can be opened, with an identifier, two endpoints and an
  open or closed state.
- **Light**: a light source with an identifier, a position, a range, and optionally a colour
  and an intensity.
- **Geometry set**: a collection of walls, doors and lights sharing one unit and one
  coordinate origin.
- **Provenance**: the record of which input items each output item came from.
- **Universal VTT document**: the export file, containing the map size, the grid, the walls,
  doors and lights, and the embedded image.
- **Problem**: one validation finding, with a location in the document and a description.
- **Tool description**: the short text that tells an agent what a tool does, when to use it
  and what it returns.
- **Tool error**: the answer to invalid input, naming the value at fault, the reason and what
  is acceptable.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All 14 tools can be run individually by the developer against a sample map with
  network access disabled.
- **SC-002**: For every tool, 10 repeated runs with the same input produce identical output.
- **SC-003**: On test maps with a known grid of 20 to 200 pixels per cell, the top-ranked
  proposal is within 1% of the true cell size and within 2 pixels of the true offset for at
  least 90% of the maps.
- **SC-004** *(provisional)*: On test maps with no drawn grid:
  - (a) no wrong proposal has a confidence of 0.5 or more. A proposal is wrong when its cell
    size is more than 1% from the map's true cell size. This explicitly includes harmonics:
    half, double or any other multiple or fraction of the true cell size is wrong. On a map
    labelled as having no true cell size, every proposal is wrong.
  - (b) at least 90% of maps labelled as having no pattern repeating at the cell size return
    "no grid found". This clause is evaluated on at least 20 such maps.
  - (c) a proposal within 1% of the true cell size, found from a repeating floor pattern,
    counts as correct.

  **Labels.** Every test map carries a label assigned by a person and fixed before the tests
  run: its true cell size, and whether a pattern repeats at that cell size. The label alone
  decides which clause a map is tested under. The detector's output never does.

  **Provisional.** The test set is smaller than clause (b) requires. It holds one map with no
  drawn grid (the tavern exported without a grid), and that map is labelled as having a
  repeating floor pattern, so it falls under clause (c). No committed map falls under clause
  (b) yet. Generated images exercise clause (b) in the unit tests but do not count toward the
  20. SC-004 stays provisional until 20 labelled maps with no drawn grid and no repeating
  pattern are in the test set.

  **Source of a floor-pattern proposal.** A proposal found from a repeating pattern, not
  from drawn grid lines, is marked estimated and unconfirmed, whatever its confidence. Like
  every unconfirmed grid, it is refused at export until the user confirms it (FR-056, FR-060).

  **What 0.5 is for.** The 0.5 in clause (a) is a test criterion only. Confidence orders the
  proposals and nothing more: no tool and no agent changes behaviour at 0.5 or at any other
  confidence value. Whether a grid may be exported is decided by its source and whether it is
  confirmed, never by confidence.

  **What 1% is for.** The 1% band defines a correct proposal for testing only. The cell size
  written to an exported file is the whole-number value the user confirmed (FR-059).
- **SC-005**: A point converted from pixels to grid units and back returns to within 0.01
  pixel of where it started, for whole and fractional grids.
- **SC-006**: On test images with known straight lines of at least one grid cell in length,
  at least 95% of the lines appear among the candidates, with endpoints within 3 pixels. This
  holds for diagonal lines as well as horizontal and vertical ones.
- **SC-014**: On test images with known circles and arcs of at least two grid cells in
  radius, at least 90% are returned as chains, and no point of a returned chain is further
  from the true curve than the permitted deviation.
- **SC-007**: After endpoints are joined, no two wall ends in the result are closer than the
  tolerance without being at exactly the same position.
- **SC-008**: A geometry set split into overlapping areas, translated, and combined again
  equals the original set, with no duplicated and no missing items.
- **SC-009**: 100% of documents returned by the assemble tool pass the validate tool, and a
  sample of them opens correctly in at least one virtual tabletop that reads Universal VTT
  files.
- **SC-010**: For a prepared set of documents each damaged in one known way, the validate
  tool reports the problem in 100% of cases.
- **SC-011**: For every tool, every documented kind of invalid input produces an error that
  names the value at fault; no invalid input produces a result.
- **SC-012**: On a 4000 by 4000 pixel map on an ordinary laptop, grid proposal and segment
  detection return within 10 seconds; crop, grid overlay and geometry overlay within 5
  seconds; and every other tool within 2 seconds. The three image tools have their own limit
  because their time is dominated by reading and writing the image, measured at up to 2.84
  seconds stand-alone on the development machine (2026-12-10, task T116).
- **SC-013**: A developer who has not seen a tool before can run it correctly on a sample map
  within 5 minutes, using only its description and its documented input shape.

## Assumptions

- **Square grids only**: grids are square. Hexagonal and isometric grids are out of scope,
  because the Universal VTT format describes square grids.
- **Straight segments only**: walls and doors are always straight segments, at any angle,
  because that is what the Universal VTT format holds. A curved wall is a run of short
  straight walls; the detection tool proposes these as a chain, and no tool has a separate
  curve shape.
- **Supported maps**: maps are PNG, JPEG or WebP images up to 8192 pixels on the longer side.
  Returned images are limited to 4096 pixels on the longer side. Both are defaults that the
  shared configuration can change (FR-070).
- **Agents decide what things are**: the tools never decide whether a line is a wall or a
  door, and never detect doors or lights (FR-065 to FR-069). Doors and lights are accepted as input, drawn,
  clipped, translated, combined and exported exactly as the agent supplies them.
- **Light and door defaults**: a door with no stated state is closed. A light with no stated
  colour or intensity gets documented default values.
- **Universal VTT definition**: "valid" means conforming to the published Universal VTT
  format as read by common virtual tabletops. The exact rules checked are written down as
  part of this feature, since the format has no single official schema.
- **Units in geometry tools**: geometry tools work in grid units only. A tolerance, whether
  supplied or defaulted, is a fraction of a grid cell.
- **Merging tolerances**: "collinear within a tolerance" takes three numbers: the gap bridged
  (default 0.10 of a cell), the sideways offset allowed (default 0.05 of a cell) and the angle
  allowed (default 2 degrees). The last two were chosen as reasonable values and were not
  given by the project owner.
- **Embedded image type**: the published format description names PNG and WebP. JPEG is also
  accepted, because real exporters embed it.
- **Curve deviation default**: the default of 0.05 of a cell for how far a chain may stray
  from a curve was chosen as a reasonable value and was not given by the project owner.
- **Region errors**: a region that extends beyond the map is rejected, not silently trimmed,
  so the agent always knows what it is looking at.
- **Endpoints meeting mid-wall**: joining includes wall ends that stop just short of the
  middle of another wall, because such gaps leak light just as corner gaps do. This goes
  slightly beyond the original description, which mentions corners only.
- **No memory between calls**: tools hold no state between calls. Selecting candidates "by
  identifier" works because repeating a detection request returns the same identifiers.
- **Local use only**: tools are called by agents and the developer within the system. Access
  control, multiple simultaneous users and public exposure are out of scope.
- **Requirements on the agent feature**: the following were decided during clarification and
  bind the later feature that builds the agents; they are recorded here because the toolbox
  relies on them, and they are not built or tested in this feature.
  - An agent always holds a cell size in pixels, with an origin, before it calls any
    geometry tool.
  - This is enforced as a precondition in the agent graph's state, not by a prompt
    instruction: an early grid-resolution step fills in the cell size before any geometry
    step can be reached.
  - On the refusal error, an agent resolves a cell size (detect, estimate or ask the user).
    It does not invent a tolerance to get past the error.
  - A grid is confirmed by the user before a Universal VTT file is written. On the export
    refusal, the agent's recovery is to ask the user to confirm the grid, showing its cell
    size, origin and source (given, detected or estimated).
  - The request to export unconfirmed is set only from the user's explicit request or from
    the run configuration (for example evaluation or batch runs). An agent never sets it on
    its own, and never in response to the refusal. This is enforced in the agent graph, not
    only in the prompt: the option is not among the arguments the model can fill in, and
    the graph supplies it from the user's request or the run configuration.
  - When a file is exported unconfirmed, the agent's final message to the user says so and
    gives the grid's source and confidence.
  - When export refuses a cell size that is not a whole number of pixels, the agent rounds
    it to the nearest whole number, shows the user the rounded grid, and exports only after
    the user confirms it. The confirmed grid is then marked as given and confirmed. An agent
    never rounds silently.
  - An agent does not branch on a confidence value. It treats a proposal according to its
    source and whether it is confirmed.
- **Estimating a cell size**: this feature has no tool that estimates a cell size for a
  gridless map; how an estimate is produced is left to the agent feature.
- **Interface principle**: this feature has no user interface, so the design system required
  by the constitution's Interface Quality principle will be defined by the first feature that
  has one.
- **Out of scope**: the agents themselves, any AI model call, the web interface, detecting
  lights or doors, and scoring results against ground truth.
