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

| Group    | Tool                 | What the caller gets                                              |
|----------|----------------------|-------------------------------------------------------------------|
| Image    | Crop region          | One rectangular part of the map as an image, optionally enlarged  |
| Image    | Grid overlay         | The map with a given grid drawn over it                           |
| Image    | Geometry overlay     | The map with walls, doors and lights drawn over it, each labelled |
| Grid     | Propose grids        | Ranked grid proposals, or a clear "no grid found"                 |
| Grid     | Convert points       | Points converted between pixels and grid units, either direction  |
| Grid     | Snap point           | The nearest grid intersection, cell edge or cell centre, if any   |
| Geometry | Detect segments      | Candidate straight line segments in a region, each identified     |
| Geometry | Merge segments       | Collinear, overlapping or nearly touching segments made into one  |
| Geometry | Join endpoints       | Nearby endpoints brought together so corners have no gaps         |
| Geometry | Clip to area         | Only the geometry that lies inside a rectangle                    |
| Geometry | Translate            | Geometry moved between an area's coordinates and map coordinates  |
| Geometry | Combine areas        | Geometry from adjacent areas as one set, without duplicates       |
| Export   | Assemble document    | A Universal VTT document built from grid, geometry and image      |
| Export   | Validate document    | Confirmation that a document is valid, or a list of its problems  |

The users of this feature are the AI agents that call the tools, and the developer who runs the
tools directly to test them.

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
5. **Given** a grid, a point and a tolerance, **When** a grid intersection lies within the
   tolerance, **Then** the agent receives the snapped position, what kind of target it snapped
   to and how far the point moved.
6. **Given** a grid, a point and a tolerance, **When** no permitted target lies within the
   tolerance, **Then** the agent is told nothing was within tolerance and the point is returned
   unchanged.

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
4. **Given** geometry supplied in pixels, **When** the agent asks for the document to be
   assembled, **Then** the geometry is converted to grid units using the supplied grid.
5. **Given** input from which no valid document can be built (for example, no grid), **When**
   the agent asks for the document to be assembled, **Then** it receives an error and no
   document.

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
identifier, endpoints and a strength. The agent picks the real walls by identifier. It then has
the chosen segments cleaned up: collinear pieces that overlap or nearly touch are merged into
single segments, and endpoints that lie close together are joined so walls meet at corners.

**Why this priority**: This is what lets agents select instead of inventing coordinates, and
what makes walls light-tight. It comes after the earlier stories because an agent can still
supply endpoints by snapping to the grid without it.

**Independent Test**: Run detection on a test image containing known straight lines and confirm
each is found. Feed in a hand-written set of broken, overlapping and nearly-touching segments
and confirm the cleaned result has the expected segments and no gaps within tolerance.

**Acceptance Scenarios**:

1. **Given** a region containing straight edges, **When** the agent asks for candidate
   segments, **Then** it receives a list ordered from strongest to weakest, each with an
   identifier, two endpoints and a strength.
2. **Given** a region with no straight edges, **When** the agent asks for candidate segments,
   **Then** it receives an empty list, and this is not reported as an error.
3. **Given** two collinear segments that overlap or whose ends lie within the tolerance,
   **When** they are merged, **Then** the result contains one segment covering both.
4. **Given** two segments that are close but not collinear within the tolerance, **When** they
   are merged, **Then** both remain unchanged.
5. **Given** two wall ends within the tolerance of each other, **When** endpoints are joined,
   **Then** both ends are at exactly the same position.
6. **Given** a wall end within the tolerance of the middle of another wall, **When** endpoints
   are joined, **Then** the end lies exactly on the other wall.
7. **Given** any merge or join, **When** the result is returned, **Then** it states which
   input items each output item came from.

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

- **Region outside the map**: a crop, overlay, detection or clip rectangle that extends beyond
  the map, or has zero width or height, is rejected with an error that states the map's size.
- **Output too large**: an enlargement that would produce an image above the size limit is
  rejected with an error that states the largest permitted factor for that region.
- **Unreadable or oversized map**: an image that cannot be read, or exceeds the supported size,
  is rejected with an error that says which.
- **Grid that is not whole pixels**: cell sizes and offsets may be fractional; conversion and
  snapping remain exact for them.
- **Ambiguous grid**: when two proposals are equally confident (for example a cell size and
  its double), both are returned and their order is the same on every run.
- **Snap tie**: when two targets are equally near, the same one is chosen on every run,
  following a documented order.
- **Chained endpoints**: when A is within tolerance of B and B of C, but A is not within
  tolerance of C, all three are joined at one position.
- **Segments that vanish**: a segment reduced to zero length by clipping or joining is removed,
  and the result says so.
- **Mixed units**: geometry given partly in pixels and partly in grid units in one request is
  rejected.
- **Duplicate identifiers**: input in which two items share an identifier is rejected.
- **Too many candidates**: when detection finds more candidates than the requested limit, the
  strongest are returned and the result states that the list was cut short and how many were
  found.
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
- **FR-022**: The snap tool MUST move a point to the nearest grid intersection, cell edge or
  cell centre within a given tolerance, and report the snapped position, the kind of target
  and the distance moved.
- **FR-023**: The snap tool MUST let the caller restrict which kinds of target are permitted.
- **FR-024**: The snap tool MUST report that nothing was within tolerance, and return the
  point unchanged, when no permitted target is near enough.

#### Geometry tools

- **FR-025**: The detection tool MUST return candidate straight line segments found in a
  given region, ordered from strongest to weakest, each with an identifier, two endpoints and
  a strength between 0 and 1.
- **FR-026**: Candidate identifiers MUST be unique within a result and identical whenever the
  same request is repeated.
- **FR-027**: The detection tool MUST let the caller set a minimum segment length and a
  maximum number of candidates.
- **FR-028**: The merge tool MUST combine segments that are collinear within a tolerance and
  that overlap or have ends within a tolerance of each other into single segments, and leave
  all other segments unchanged.
- **FR-029**: The join tool MUST move endpoints that lie within a tolerance of each other to
  one shared position.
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

#### Export tools

- **FR-039**: The assemble tool MUST build a Universal VTT document from a grid, walls,
  doors, lights and the original image.
- **FR-040**: The assembled document MUST give all coordinates in grid units derived from the
  supplied grid, converting any geometry supplied in pixels.
- **FR-041**: The assembled document MUST embed the original image unchanged.
- **FR-042**: The assemble tool MUST return either a document that passes the validate tool
  or an error; it MUST NOT return an invalid document.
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
  from the map's top-left corner. Defines the conversion between pixels and grid units.
- **Grid proposal**: a possible grid with a confidence.
- **Point**: a position, labelled as pixels or grid units.
- **Snap target**: a grid intersection, a cell edge or a cell centre.
- **Candidate segment**: a detected straight line with an identifier, two endpoints and a
  strength. A suggestion, not yet a wall.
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
- **SC-004**: On test maps with no grid, "no grid found" is returned for at least 90% of the
  maps.
- **SC-005**: A point converted from pixels to grid units and back returns to within 0.01
  pixel of where it started, for whole and fractional grids.
- **SC-006**: On test images with known straight lines of at least one grid cell in length,
  at least 95% of the lines appear among the candidates, with endpoints within 3 pixels.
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
- **SC-012**: On a 4000 by 4000 pixel map on an ordinary laptop, every tool returns within 10
  seconds, and every tool other than grid proposal and segment detection returns within 2
  seconds.
- **SC-013**: A developer who has not seen a tool before can run it correctly on a sample map
  within 5 minutes, using only its description and its documented input shape.

## Assumptions

- **Square grids only**: grids are square. Hexagonal and isometric grids are out of scope,
  because the Universal VTT format describes square grids.
- **Straight segments only**: walls and doors are straight segments. Curved walls are
  represented by several short segments chosen by the agent.
- **Supported maps**: maps are PNG, JPEG or WebP images up to 8192 pixels on the longer side.
  Returned images are limited to 4096 pixels on the longer side.
- **Agents decide what things are**: the tools never decide whether a line is a wall or a
  door, and never detect doors or lights. Doors and lights are accepted as input, drawn,
  clipped, translated, combined and exported exactly as the agent supplies them.
- **Light and door defaults**: a door with no stated state is closed. A light with no stated
  colour or intensity gets documented default values.
- **Universal VTT definition**: "valid" means conforming to the published Universal VTT
  format as read by common virtual tabletops. The exact rules checked are written down as
  part of this feature, since the format has no single official schema.
- **Units in geometry tools**: geometry tools work in either pixels or grid units, as long as
  everything in one request uses the same unit. Tolerances are given in that same unit.
- **Region errors**: a region that extends beyond the map is rejected, not silently trimmed,
  so the agent always knows what it is looking at.
- **Endpoints meeting mid-wall**: joining includes wall ends that stop just short of the
  middle of another wall, because such gaps leak light just as corner gaps do. This goes
  slightly beyond the original description, which mentions corners only.
- **No memory between calls**: tools hold no state between calls. Selecting candidates "by
  identifier" works because repeating a detection request returns the same identifiers.
- **Local use only**: tools are called by agents and the developer within the system. Access
  control, multiple simultaneous users and public exposure are out of scope.
- **Interface principle**: this feature has no user interface, so the design system required
  by the constitution's Interface Quality principle will be defined by the first feature that
  has one.
- **Out of scope**: the agents themselves, any AI model call, the web interface, detecting
  lights or doors, and scoring results against ground truth.
