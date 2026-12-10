# Research: Agent Toolbox

**Date**: 2026-12-09 | **Plan**: [plan.md](plan.md)

Everything marked **Verified** was run or read on 2026-12-09, not recalled. Library behaviour
was checked in a scratch environment with the pinned versions below. Detection approaches were
compared on six real maps (see R5 and R6).

## R1. Library versions

**Decision**: pin the latest stable release of each library, as listed on PyPI on 2026-12-09.

| Library                | Version   | Notes                                                       |
|------------------------|-----------|-------------------------------------------------------------|
| Python                 | 3.12      | Ubuntu 24.04 system interpreter (3.12.3)                    |
| uv                     | 0.13.13   | Lockfile `uv.lock`, `uv sync --frozen` in the image         |
| fastmcp                | 4.2.8     | Built on the MCP Python SDK v2 (`mcp` 2.3.0)                |
| pydantic               | 2.14.4    |                                                             |
| numpy                  | 2.5.5     | Requires Python 3.12 or later                               |
| opencv-python-headless | 5.1.0.95  | Major version 5; `HoughLinesP` and `LineSegmentDetector` present |
| pillow                 | 13.0.0    |                                                             |
| shapely                | 2.2.0     |                                                             |
| jsonschema             | 4.26.0    | Validates Universal VTT documents against the schema file   |
| pytest                 | 9.2.0     |                                                             |
| pytest-asyncio         | 1.5.0     | Required by FastMCP's testing guide (`asyncio_mode = "auto"`) |
| hypothesis             | 6.170.35  |                                                             |
| ruff                   | 0.17.6    |                                                             |
| pyright                | 1.1.414   | Strict mode                                                 |

**Verified**: all runtime libraries install together on Python 3.12 and import.

**Rationale**: the project owner asked for latest stable, pinned. Two of these (FastMCP 4,
OpenCV 5) are major versions with changed APIs, which is why nothing below relies on memory.

**Alternatives considered**: `jsonschema` is the one library not on the owner's list. Hand-coded
validation was rejected because the plan requires the format to be a JSON Schema file used by
both builder and validator. `fastjsonschema` was rejected as less maintained and weaker on
error paths.

## R2. FastMCP 4.2 over streamable HTTP

**Decision**: one FastMCP server, run with `mcp.run(transport="http", host="0.0.0.0",
port=8000, stateless_http=True, ...)`. The MCP endpoint is `/mcp`. A health route is added with
`@mcp.custom_route("/health", methods=["GET"])`.

**Verified** (FastMCP docs "HTTP Deployment", and by running the server in process):

- `transport="http"` is streamable HTTP. `"sse"` is the legacy transport and is not used.
- `stateless_http=True` creates a fresh context per request. It fits this feature because
  every tool call is self-contained (FR-010), and it means a restarted container never strands
  a client session.
- Custom routes sit beside `/mcp` and are not subject to MCP authentication.
- FastMCP 4 ships `httpx2`, not `httpx`. Tests that drive the ASGI app import `httpx2`.

**Alternatives considered**: mounting the MCP app inside a FastAPI application was rejected as
an extra framework with nothing to do (Principle XII). Stateful sessions were rejected because
nothing in the toolbox needs a session.

## R3. Host and origin checks with a Docker Compose service name

**Decision**: `host_origin_protection=True` with `allowed_hosts` read from the environment
variable `TOOLBOX_ALLOWED_HOSTS`, defaulting to `["toolbox"]` (the Compose service name).
`allowed_origins` stays empty: no browser calls this server.

**Verified** by sending `initialize` requests with different `Host` headers:

| `Host` header     | Result with `allowed_hosts=["toolbox"]` |
|-------------------|------------------------------------------|
| `toolbox:8000`    | 200                                      |
| `toolbox`         | 200                                      |
| `localhost:8000`  | 200 (loopback names are always allowed)  |
| `127.0.0.1:8000`  | 200                                      |
| `evil.com`        | 421                                      |

A bare hostname in `allowed_hosts` matches that host on any port, so no port needs listing.
`/health` answers 200 under the same settings.

**Also accepted** (found during task T081, 2026-12-10; kept by the project owner's decision):
the address a request arrived on. FastMCP adds the ASGI scope's `server` address to the
allowed hosts unless it is unspecified (`0.0.0.0`). In the container that is the container's
own address, so `Host: <container IP>:8000` is accepted as well. The full rule is therefore: an
allowed host on any port, a loopback name, or the address the request arrived on; anything else
gets 421. The unit test of the app (`tests/unit/server/test_app.py`) states and tests the rule
this way.

**Rationale**: the default (`False`) gives no protection at all, and `"auto"` only protects
servers bound to localhost, which a container bound to `0.0.0.0` is not. Explicit protection
with the service name gives a server reachable as `http://toolbox:8000/mcp` from other
containers and as `http://localhost:8000/mcp` from the host, and nothing else.

## R4. Tool registration, schemas and errors

**Decision**:

- Each tool has one Pydantic input model and one output model. A small registration helper
  turns the input model's fields into the tool's parameters, so an agent sees flat arguments
  (`points`, `tolerance`), not a wrapper (`request: {...}`).
- Output models are returned directly; FastMCP publishes them as the tool's output schema and
  sends them as structured content.
- Core raises typed errors. The server converts each into `fastmcp.exceptions.ToolError`, whose
  text is the JSON body defined in `toolbox/contracts/schemas/tool_error.json`. The client receives a
  tool result with `isError: true`.
- Input validation failures raised by FastMCP are intercepted in an `on_call_tool` middleware
  and rewritten into the same body.
- Every tool is registered with `annotations={"readOnlyHint": ..., "idempotentHint": True}`.

**Verified**:

- A function whose single parameter is a model is advertised with one top-level property,
  `request`. A function whose signature is generated from the model's fields is advertised
  with the model's own properties, `additionalProperties: false`, and the same required list.
- A misspelt argument (`tolrance`) is rejected, not ignored.
- `ToolError("...")` arrives at the client as `is_error=True` with the message intact.
- FastMCP's own validation message is raw Pydantic text ending in a documentation link. It
  names the field but does not say what is acceptable, so it does not meet FR-003 unaided.
  Hence the middleware.

**Rationale**: flat arguments are what agents handle best and what the JSON Schemas in
`contracts/` describe. A JSON body in the error text keeps the message readable to a model and
parseable by code.

**Alternatives considered**: FastMCP's built-in `ErrorHandlingMiddleware` was rejected because
it turns exceptions into JSON-RPC errors, and a tool failure the agent can act on belongs in a
tool result.

**As built** (tasks T074 to T077, 2026-12-10, checked against the FastMCP 4.2.8 source):

- Tools are registered as `fastmcp.tools.Tool` subclasses whose `parameters` is the input
  model's own JSON Schema, not as functions with a generated signature. FastMCP does not
  validate the arguments of such a tool; they reach `invoke` as sent, and `invoke` validates
  them as it does for the command line.
- The one input FastMCP refuses itself is a `tools/call` whose `arguments` is not an object: the
  MCP SDK rejects the request as JSON-RPC `-32602` before any tool runs. The middleware's
  `on_request` sees the raw parameters and returns a tool result carrying the body `invoke`
  gives the same arguments, so it equals what the command line prints.
- The server is built with `dereference_schemas=False`, so the advertised schemas keep their
  `$defs` and `$ref` and equal the committed contracts (Phase 9). **Unverified**: whether each
  model provider's tool-calling handles `$ref` in a tool's input schema. FastMCP's documentation
  names one client (VS Code Copilot) that does not. To be checked at the start of the first
  agent feature, against each provider that feature uses.

**Error codes are declared per tool and verified by test** (decided by the project owner on
2026-12-10, tasks T084 and T085):

- Each tool module declares `ERRORS`: the codes its `run` raises after validation, from core or
  the store. `invoke.added_codes(name)` declares the codes `invoke`'s own rules add:
  `invalid_input` and `internal_error` for every tool, `cell_size_missing` for
  `detect_segments`, and `duplicate_id` for every tool whose input holds a `GeometrySet`, whose
  validator refuses a repeated identifier. The registry carries the combination per tool, and
  the catalogue lists it.
- `tests/contract/test_error_codes.py` holds one request for every tool and every code it
  lists, and checks that the request produces that code and that the tool lists exactly the
  codes its requests produce. The tests, not the design catalogue, decide what a tool lists:
  `assemble_uvtt` lists `image_too_large`, which the design catalogue left out, because it
  reads the map through the same store check as the image tools.
- `invoke` checks every code it is about to return against the tool's list. An undeclared code
  is returned unchanged, with `"undeclared": true` in the call's log record, and an autouse
  fixture in `tests/conftest.py` fails any test during which one was returned.
- Static analysis of the call graph was tried and rejected: it misses codes raised by model
  validation and reports codes a tool cannot reach.

**First use from the catalogue alone** (SC-013, task T113, 2026-12-10). This was **an agent's
first use, not a person's**: a fresh Claude subagent, with no other context, was given only
the `overlay_geometry` section of `docs/tool-catalogue.md`, the identifier of the tavern map
and the command line to call it with. It was told not to read the repository and to make one
successful call with a wall, a door and a light of its own choosing.

| Tool | Time to first success | Calls | Failed |
|------|----------------------:|------:|-------:|
| `overlay_geometry` | 23.4 s | 5 | 4 |

Each failure was `invalid_input`, naming the field, and each fixed one wrong guess:

1. `geometry.walls[0].points`: a wall was guessed as `{id, points: [[x, y], [x, y]]}`; the
   error listed the accepted names `id, a, b`.
2. `geometry.lights[0].radius`: guessed `radius`; the error listed `id, position, range,
   color, intensity`.
3. `grid.origin_px`: sent `[0, 0]`; the error said it accepts an object with `x_px, y_px`.
4. `geometry.unit`: sent `"cell"`; the error said it must be `"grid"`.

None could have been avoided from the entry: it names the fields of `grid` and `geometry` but
not what is inside them (a wall's `a` and `b`, a point's `x` and `y`, a light's `position`
and `range`, `origin_px` as `x_px` and `y_px`, the values of `source` and `unit`). The errors
made up for it, one field per call, because an error reports its first problem and a count
of the rest. Well under 5 minutes for an agent; a person reading the same entry would hit
the same four gaps. Describing nested objects in the catalogue would close them; that is a
change to the catalogue generator and is not made in this task.

## R5. Grid proposals

**Decision**: autocorrelation of edge profiles, per axis.

1. Convert to grey, take the absolute horizontal and vertical gradients, and sum each along
   its axis to get two one-dimensional profiles.
2. Remove the slow trend from each profile and normalise it.
3. Autocorrelate. The lag of the strongest peak is the cell size; its height is the raw
   confidence.
4. Refine the cell size to a fraction of a pixel from the position of the peak at a high
   multiple of the lag.
5. Find the offset from the phase of the profile at that period.
6. Resolve multiples: for each candidate period, also score its half and its double, and
   require the two axes to agree. Return up to five proposals, most confident first.
7. Below a confidence floor, return "no grid found".

**Measured** on six maps at three scales (18 cases). "Correct" means within 1% of the true
cell size on both axes.

| Method              | Correct | Typical failure                                              |
|---------------------|---------|--------------------------------------------------------------|
| Autocorrelation     | 11 / 18 | Returns double the true size (84 for 42, 197 for 98.6)       |
| Fourier peak        | 10 / 18 | Locks onto a harmonic (19.2 for 95.9, 21 for 42)             |

On the 12 cases with a drawn grid, autocorrelation was right on both axes in 9. In the other
3 it returned exactly double the true size, on one axis or both. When right, it was within
0.02 pixel of the true size, including the fractional sizes 95.9 and 98.64, and the offset was
within 1.5 pixels. Each run took under 10 ms on a 2400 pixel map.

**Rationale**: every autocorrelation failure on a gridded map was an exact double. Step 6
(score the half and the double, require the axes to agree) addresses exactly that failure. The Fourier failures are not multiples of anything simple and are harder to
correct.

**Known failure cases**:

- **A map with no drawn grid can still produce a proposal.** The tavern exported without a
  grid gave the correct cell size (70) in two of three cases, because floor tiles repeat at
  the cell size. This is useful, but it is not "no grid found".
- **Peak height alone does not separate gridded from gridless maps.** Scores were 0.63 to
  0.79 for the three Dungeondraft maps with a grid, but only 0.30 to 0.55 for the gridded
  Dungeon Alchemist map, which overlaps the gridless tavern (0.35 to 0.45). The second
  gridless map scored 0.15 to 0.27. The confidence measure therefore needs a second signal,
  such as how narrow the periodic lines are, and is settled during implementation against the
  sample maps and recorded here.
- **SC-004 was restated on 2026-12-09** and is provisional. It now has three clauses judged
  against human-assigned map labels, counts harmonics as wrong, and needs 20 labelled maps
  for its "no grid found" clause, which the test set does not yet have.

**Telling drawn lines from a repeating pattern** (added 2026-12-09, FR-060). The project
owner decided that a proposal inferred from a floor pattern is marked estimated, and one from
drawn grid lines detected. The tool therefore has to tell the two apart. This is the same
second signal the confidence measure needs (for example, how narrow and how continuous the
periodic lines are), and **it has not been demonstrated yet**: the measurements above used
peak height only. The rule is conservative by design: when the tool cannot tell, it marks the
proposal estimated, so the worst outcome of a weak signal is an unnecessary confirmation, not
an unconfirmed export. The signal is chosen and measured in the first grid task, and the
result recorded here.
- Maps whose only periodic content is texture at a different period (planks, bricks) may
  produce a wrong, low-confidence proposal.

**As implemented and measured** (2026-12-09, tasks T037 and T038). This settles the signal
left open above. The detector was built and its constants chosen on generated images only;
the sample maps were measured once, afterwards, and nothing was changed to fit them.

*Three measurements, kept apart.* For each candidate cell size the tool measures:

- **Periodicity** (steps 3 and 6): the autocorrelation at the multiples of the size, taken
  as the weakest of four averages (all multiples, and those not divisible by 2, 3 and 5),
  minus the strongest average found between the multiples (at the multiples of the size's
  half, third, fifth and seventh). The first part rejects half the true size, the second
  rejects double and other multiples. The value used is the smaller of the two axes.
- **Line coverage** (the signal for FR-060): the share of the candidate grid's line length
  on which a thin stroke is present. A stroke is a pixel darker, or lighter, than the map a
  few pixels to both of its sides, after averaging 15 pixels along the line. It counts as
  present where it stands out more than 90% of the places beside the line in the same rows,
  so plain texture scores about 0.1 whatever its contrast. The edge between two floor tiles
  is a step and not a stroke, and the joints of a tiled floor end where the floor ends, so
  both score low. The value used is the smaller of the two axes.
- **Offset** (step 5): the profile folded at the cell size, and the centre of mass around its
  highest point.

*Decisions.* A candidate is proposed when its periodicity reaches a floor. It is marked
`detected` when its line coverage reaches a threshold and `estimated` otherwise. The two
constants were first fixed on generated images, at 0.2 and 2/3, before the sample maps were
measured; the project owner then set them to 0.15 and 0.6 (see below).

*Step 7 differs from its wording above.* Step 7 says "below a confidence floor". FR-061
forbids any behaviour that depends on a confidence value, so the floor is on periodicity, a
measurement of the image. The confidence is computed last, as periodicity x (0.4 + 0.6 x
line coverage), and is used only to sort. A test replaces the confidence function with
constants and checks that the same grids, sources and `found` come back.

*On the six sample maps* (all labelled 70 pixels a cell, origin at 0):

| Map | Label: drawn grid | Size found | Periodicity (across / down) | Line coverage (across / down) | Result |
|-----|:---:|---:|---|---|---|
| `castle_map` | yes | 70.005 | 0.46 / 0.39 | 0.71 / 0.69 | 70.005, detected. Matches. |
| `mine_map` | yes | 69.99 | 0.47 / 0.197 | 0.70 / 0.67 | No grid found: 0.197 is under the 0.2 floor. **Disagrees.** |
| `tavern_map_grid` | yes | 69.988 | 0.42 / 0.41 | 0.65 / 0.68 | 69.988, estimated: 0.65 is under 2/3. Size and offset match, **source disagrees.** |
| `tavern_map_grid_no_light` | yes | 69.99 | 0.50 / 0.51 | 0.66 / 0.69 | 69.99, estimated: 0.66 is under 2/3. Size and offset match, **source disagrees.** |
| `tavern_map_no_grid` | no | 70.00 | 0.09 / 0.08 | 0.12 / 0.13 | No grid found. No clause of SC-004 is broken. |
| `tavern_map_no_grid_no_light` | no | 70.00 | 0.10 / 0.10 | 0.08 / 0.11 | No grid found. No clause of SC-004 is broken. |

*How well the signals separated the samples.*

- **Cell size.** On all six maps the candidate with the highest periodicity was 70 pixels,
  within 0.02%, and every multiple of it (140, 210, 280) scored between -0.03 and 0.03. The
  doubles that made up every failure in the first measurement did not occur. Offsets were
  within 0.5 pixel on the four maps where a grid was proposed or measured.
- **Line coverage separates drawn from not drawn with a wide gap**: 0.65 to 0.71 on the four
  maps with a drawn grid, 0.08 to 0.13 on the two without. Any threshold from about 0.2 to
  0.6 would have marked all six as labelled. The threshold chosen beforehand, 2/3, lies
  inside the drawn group, so two of the four drawn-grid maps came back `estimated`. This is
  the conservative error FR-060 allows, but it disagrees with the labels. The 2/3 came from
  the reasoning that a grid of half the true size has every other line missing and scores
  about 0.5 to 0.58; on real maps a drawn grid reaches only about 0.7, because lines are
  lost under dark and busy areas.
- **Periodicity separates gridded from gridless**: 0.39 to 0.51 on three drawn-grid maps
  and 0.197 on the mine's vertical axis, against 0.08 to 0.10 on the gridless tavern. The
  floor of 0.2 lies 0.003 above the mine's value, so the mine returns "no grid found".
- **The gridless tavern is no longer proposed.** The first measurement returned 70 for it in
  two of three cases from the floor pattern. With multiples subtracted, its periodicity is
  0.09, well under the floor. SC-004 (c) accepts a floor-pattern proposal as correct but
  does not require one, so no clause is broken, but an estimate that was available is lost.

*Decided by the project owner* (2026-12-09, after seeing the table above): the line-coverage
threshold is 0.6 and the periodicity floor is 0.15. The table shows the measurement made
with the earlier values (2/3 and 0.2), which is why the decision was needed. With the new
values:

| Map | Result | Against its label |
|-----|--------|-------------------|
| `castle_map` | 70.005, detected, confidence 0.318 | Matches |
| `mine_map` | 69.994, detected, confidence 0.158 | Matches |
| `tavern_map_grid` | 69.988, detected, confidence 0.325 | Matches |
| `tavern_map_grid_no_light` | 69.99, detected, confidence 0.396 | Matches |
| `tavern_map_no_grid` | No grid found | No clause of SC-004 broken |
| `tavern_map_no_grid_no_light` | No grid found | No clause of SC-004 broken |

The margins are small and come from six maps made in one tool at one cell size: the mine's
periodicity (0.197) is 0.047 above the floor, and the lowest drawn-grid coverage (0.65) is
0.05 above the threshold. A grid of half the true size scores about 0.5 to 0.58 on
coverage, so the threshold of 0.6 has little room below it either. The tavern's floor
pattern (periodicity 0.08 to 0.10) is still not proposed; lowering the floor far enough to
bring it back would leave almost no margin over the generated gridless images, whose highest
periodicity that is not a true cell size is 0.07. These values should be measured again when
maps from other tools and at other cell sizes are added.

*SC-003 on the samples*: 4 of the 4 drawn-grid maps have the right size and offset on top
(3 of 4 before the owner's decision). On the 39 generated images with a drawn grid: 39 of 39.

*SC-004 clause (b)*: **0 of the 20 labelled maps it needs.** No sample map is labelled as
having no drawn grid and no pattern at the cell size; the two gridless samples are both the
tavern, labelled with a floor pattern. On 26 generated images with that label, 24 returned
"no grid found" (92%); the two that did not have walls on multiples of the cell size and
returned that size, estimated, at a confidence under 0.16. Generated images do not count
toward the 20. SC-004 stays provisional.

*Known limits.* A tiled floor whose joints cover the whole map cannot be told from a drawn
grid and is marked `detected`. A drawn grid whose lines are wider than about a tenth of a
cell, or hidden over more than two fifths of their length, is marked `estimated`. Cell sizes
under 12 or over 300 pixels, or of which fewer than three fit across the image, are not
looked for.

**Alternatives considered**: Hough-based detection of the grid lines themselves was rejected
because drawn grids are faint and often broken by map content, where a summed profile is
robust to both.

## R6. Candidate segments and chains

**Decision**: one pipeline for straight candidates and chains.

1. Blur, then detect edges (Canny).
2. Link edge pixels into contours.
3. Simplify each contour to a polyline that strays no further than `max_deviation` from it
   (Douglas-Peucker, `approxPolyDP`).
4. A run of the polyline that is one long piece is a straight candidate. A run of several
   short pieces turning the same way is a chain.
5. Merge candidates that describe the same edge (the two sides of a drawn wall, fragments of
   one line) before ranking.
6. Score strength, rank, and cut to `max_candidates` without splitting a chain.

**Measured**: share of true wall length that lies within 0.15 cell of some candidate, using
the walls stored in each map's file as the reference, on whole maps of 25 by 25 cells.

| Map                  | Hough (probabilistic) | Line segment detector | Contours + simplification |
|----------------------|-----------------------|-----------------------|---------------------------|
| Tavern               | 99.9% (1,966)         | 97.3% (2,000)         | 99.9% (11,677)            |
| Tavern, no grid      | 90.9% (1,139)         | 77.7% (296)           | 99.9% (12,443)            |
| Mine (cave)          | 50.4% (2,110)         | 4.8% (566)            | 84.3% (23,836)            |
| Castle (curved)      | 72.9% (1,995)         | 22.6% (1,729)         | 100.0% (22,629)           |
| Dungeon Alchemist    | 67.8% (1,531)         | 81.6% (457)           | 95.6% (22,813)            |

Numbers in brackets are how many candidates were returned. All three methods gave identical
output on repeated runs. Each took 40 to 250 ms per map.

**Rationale**: contours with simplification is the only approach that finds cave and curved
walls (84% to 100%), and it yields chains directly, because a simplified contour is already an
ordered run of segments sharing endpoints. The other two find straight pieces only and miss
most of a cave.

**Main risk: far too many candidates.** Every method returns thousands of candidates per map,
because floor texture, grid lines and furniture all produce edges. An agent cannot choose among
thousands. Ranking by a simple strength (mean gradient along the segment, weighted by length)
does not solve it: the 100 strongest candidates cover only 6% to 61% of true wall length, and
the 300 strongest 7% to 78%. An 8 by 8 cell region of the castle still gives 56 to 242 Hough
candidates.

This is the largest technical risk in the feature. The plan handles it in four ways:

- **Merge before ranking** (step 5), which removes the doubled and fragmented candidates that
  make up much of the count.
- **A better strength score.** Walls separate two different surfaces; grid lines and texture
  do not. Strength will compare the image on the two sides of a candidate at cell scale, not
  only the gradient on it.
- **Detection by region.** Agents work area by area, so the limit of 60 applies to a few
  cells, not to a whole map.
- **A first implementation task that measures this again** with steps 5 and 6 in place, on the
  sample maps, before the remaining geometry tools are built. Its target: in an 8 by 8 cell
  region, the 60 strongest candidates cover at least 80% of true wall length on the tavern and
  castle maps. If the target is missed, the result is recorded here and the project owner
  decides whether to accept a lower figure or change the approach.

Agents are not blocked if candidates stay noisy: they can still place wall ends themselves
with `convert_points` and `snap_points`. Candidates are an aid, and SC-006 and SC-014 are
stated on test images with known lines, which this approach meets.

**Determinism**: `HoughLinesP` is randomised internally, though it repeated exactly in these
runs. The chosen pipeline uses no randomised step. OpenCV's thread count is fixed in the
configuration module so results do not depend on the number of processor cores.

**Alternatives considered**: the line segment detector was rejected (4.8% on the cave map).
Probabilistic Hough was rejected as the primary method because it cannot return curves and is
randomised by design. Learned edge detectors were rejected outright (Principle II).

### Gate measurement (task T047, 2026-12-09)

**Result: the tavern meets the target and the castle keep misses it. The detector was not
changed after measuring.**

**Decision (project owner, 2026-12-09): accept the figures as measured and continue.** The
castle's 60.6% is accepted as a known limit of this approach on walls drawn as rows of blocks.
Candidates are an aid, not a requirement: where they are poor, agents place wall ends
themselves with `convert_points` and `snap_points`. Ranking changes and detection of walls
drawn as a band were considered and not taken up in this feature.

Measured with `toolbox/scripts/measure_candidates.py` on the detector as committed in
`4e1f60a`, default settings, 60 candidates per region.

How it measures. A point of a reference wall (the `line_of_sight` polylines of the map's own
`.dd2vtt`; doors are not walls) is covered when it lies within 0.15 cell of a candidate whose
direction is within 15 degrees of the wall's. The angle keeps a candidate that only crosses a
wall from counting. A 25 by 25 cell map needs four 8-cell regions each way to be covered, so
each map is measured in 16 regions starting at cells 0, 6, 11 and 17, which overlap evenly. A
map's figure is covered length over wall length, summed over its regions. A region with less
than one cell of wall would be skipped; none was.

| Map | Covered by the 60 strongest | Regions | Regions at 80% or more | Covered with no limit |
|-----|-----------------------------|---------|------------------------|-----------------------|
| Tavern (`tavern_map_grid`) | **80.6%** of 179.1 cells | 16 | 11 | 92.1% |
| Castle keep (`castle_map`) | **60.6%** of 282.9 cells | 16 | 4 | 77.5% |

"No limit" asks for 500 candidates. It is not the gate; it separates walls that were never
detected from walls that were detected and ranked below the sixtieth place.

Worst three regions (x and y in cells):

| Map | Region | Covered | Wall missed |
|-----|--------|---------|-------------|
| Tavern | x 11-19, y 0-8 | 56.8% (80.6% with no limit) | Interior partitions between two rooms: a timber beam with the same parquet on both sides. Detected, ranked out. |
| Tavern | x 0-8, y 11-19 | 62.9% (68.6%) | The diagonal outer wall beside a window, and a short upright next to it. Mostly not detected; most of the 60 places went to the dotted grid on the grass. |
| Tavern | x 6-14, y 0-8 | 66.2% (91.4%) | Interior partitions again, and the wall between two rooms. Detected, ranked out behind bed and pillow outlines. |
| Castle | x 11-19, y 11-19 | 0.0% (0.0%) | One cell of the courtyard building's wall, the only wall in the region. Not detected. |
| Castle | x 6-14, y 11-19 | 40.2% (69.0%) | The top wall of the courtyard building: irregular stone blocks, the reference running through the middle of them. |
| Castle | x 0-8, y 11-19 | 43.0% (61.4%) | Both parapets of the curtain wall: a row of separate outlined stone blocks, with no continuous edge where the reference runs. |

The next worst castle region, x 0-8, y 17-25 (43.8%), is the round corner tower: the left
half of its ring of blocks was not returned; the right half came back as a chain.

Why the castle misses.

- **Not detected at all: 22.5% of its wall length**, with any number of candidates. Its walls
  are drawn as rows of separate stone blocks, each with its own black outline. The reference
  wall runs down the middle of the row, where the image has no continuous edge. The nearest
  continuous edges, the rims of the walls' soft shadows, lie 0.25 to 0.3 cell away, outside
  the 0.15 cell that counts.
- **Detected but ranked out: a further 17 points** (11.5 on the tavern). Three things take the
  60 places. Chains of short pieces (grass tufts, furniture, block outlines) hold 33 to 50 of
  the 60, and the median candidate is 0.14 to 0.25 cell long. The dotted grid lines are long
  and score through the "line on one surface" part of the strength. The edges of baked
  lighting and of shadows are real borders between two surfaces and are long, so they rank
  high legitimately. Against these, a partition with the same floor on both sides has almost
  no two-sided difference and depends on the weaker line score.

For information only, not part of the gate: tavern without lighting 78.6%, tavern without a
grid 82.5%, tavern without either 75.8%, mine 13.4%. The mine's cave walls are far below any
of the others and need their own look before this approach is relied on for caves.

## R7. Units, tolerances and where a grid is required

**Decision**: geometry is exchanged in grid units only. Pixels appear in exactly three places:
image regions, the grid's own definition, and `convert_points`. Tolerances are in cells and
their defaults live in one configuration module.

**Consequence for the spec**: with geometry in cells, a tolerance of 0.10 of a cell needs no
grid to interpret, so `merge_segments`, `join_endpoints`, `clip_geometry`,
`translate_geometry`, `combine_areas` and `snap_points` take no grid at all. The refusal
required by FR-053 and FR-054 can therefore arise at one tool only, `detect_segments`, which
turns pixels into cells and so requires a grid. Its error tells the caller to resolve a cell
size first.

This is stricter than the spec, which allowed geometry tools to accept pixels (FR-005, FR-040,
the "Units in geometry tools" assumption). The invariant the project owner asked for, that an
agent holds a cell size before calling any geometry tool, becomes structural: geometry in
cells cannot be written down without one. The spec should be updated to match; see the plan's
"Differences from the spec".

**Alternatives considered**: accepting both units in every geometry tool was rejected. It
doubles the input shapes, makes mixed-unit mistakes possible, and re-creates the missing-grid
case in six tools.

## R8. Image and document storage

**Decision**: a store on one declared volume, addressed by content.

- An identifier is `img-` or `doc-` plus the first 16 hexadecimal digits of the SHA-256 of
  the file's bytes.
- Files are written to a temporary name and renamed, so a reader never sees half a file.
- The layout is a documented contract (`contracts/store-layout.md`). The agent service puts
  an uploaded map into the store by following that contract, and reads returned images the
  same way. No code is shared between the containers (Principle I).

**Rationale**: content addressing gives determinism for free. The same crop request produces
the same bytes, hence the same identifier, hence identical tool output (FR-001). It also makes
writes idempotent and safe when two containers write the same file.

**Universal VTT documents go through the store too**, because a document embeds the whole
image and would otherwise travel through a tool call. `assemble_uvtt` returns a document
identifier and `validate_uvtt` takes one.

**Not in this feature**: removing old files from the volume. Derived images accumulate. A
clean-up policy belongs to the feature that owns jobs.

**Known optimisation not taken (task T116, 2026-12-10)**: when an image tool writes its
result, `put` decodes the freshly encoded PNG a second time to check its type and size,
although the tool has just produced those bytes. This costs about 0.3 seconds per image tool
on a 4000 by 4000 pixel map. It was left in place, the store's check on everything it writes
kept whole, and SC-012 was changed instead to give `crop_region`, `overlay_grid` and
`overlay_geometry` a 5 second limit. Times measured on the development machine (WSL 2,
12 cores), in seconds, against the earlier 2 second limit:

| Tool | After the T112 fixes | In the full integration run | Performance test alone |
|---|---:|---:|---:|
| overlay_grid | 1.80 | 4.23 | 2.06 |
| crop_region | 1.84 | 2.76 | 2.84 |
| overlay_geometry | 1.75 | 5.17 | 1.90 |
| snap_points | 0.72 | 2.34 | 0.79 |
| assemble_uvtt | 1.16 | 2.29 | 1.22 |

In the full integration run every tool slowed together, snap_points included, because other
test containers shared the machine; the performance test was therefore given its own marker
and runs alone. Of the image tools' remaining time, encoding the output PNG takes about 0.8
seconds and decoding the input about 0.67 seconds.

**Alternatives considered**: returning images as MCP image content was rejected by the project
owner's design decision, and would also make every result large. Random identifiers were
rejected because they break FR-001.

## R9. Universal VTT format

**Decision**: the format is `uvtt.schema.json`, written from the published description and
used by both the builder and the validator. Rules a schema cannot express are checked in code.

**Verified** against the developer section of the published description
(`https://arkenforge.com/universal-vtt-files/`) and against files exported by Dungeondraft
(format 0.3) and Dungeon Alchemist (format 0.2):

- Top-level fields: `format`, `resolution` (`map_origin`, `map_size`, `pixels_per_grid`),
  `line_of_sight`, `objects_line_of_sight`, `portals`, `environment`, `lights`, `image`.
- All positions and sizes are in grid squares.
- **`pixels_per_grid` is an integer.**
- A door is a portal: `position`, `bounds` (two points), `rotation` in radians, `closed`,
  `freestanding`.
- A light has `position`, `range`, `intensity`, `color`, `shadows`.
- Colours in real files are eight hexadecimal digits, alpha first, with no `#`.
- The description says the image is PNG or WEBP. Dungeon Alchemist embeds JPEG, and
  importers accept it, so the validator accepts all three.
- Dungeon Alchemist omits `objects_line_of_sight`, so it is optional.

**How the toolbox writes a document**: format 0.3; each wall as a two-point entry in
`line_of_sight`; each door as a portal with `closed` taken from its state, `position` at its
midpoint and `rotation` from its direction; colours as `ff` plus the six digits; `environment`
with `baked_lighting: true` and white ambient light; `objects_line_of_sight` empty; and a
top-level `lightmap_tracer` field recording the grid's source, whether it was confirmed and
its confidence. The published description says exporters may add their own top-level fields
and gives Arkenforge's `software` and `creator` as examples, so this is within the format.

**Known limitations**:

- **Fractional cell sizes cannot be exported exactly.** The format holds a whole number of
  pixels per cell, and the image must be embedded unchanged (FR-041), so it cannot be
  resampled to fit. `assemble_uvtt` therefore refuses a grid whose cell size is more than 0.01
  pixel from a whole number, with error code `grid_not_exportable`. It does not round the
  value itself. The recovery, decided by the project owner, belongs to the agent: round the
  cell size to a whole number, show the user the rounded grid, and export once the user
  confirms it. Rounding shifts the grid against the image by the rounding difference per
  cell (0.1 pixel per cell when 95.9 becomes 96, or 2.5 pixels across a 25 cell map), which
  is why the user must see and confirm it.
- **A grid that does not start at the image corner** is written with `map_origin` set to the
  grid coordinates of the image's top-left corner. The format allows this ("usually 0"), but
  how each virtual tabletop treats a non-zero origin was not verified. It is checked by hand
  in the quickstart's import step and the result recorded here.

### Import by hand (task T114, quickstart section 7, 2026-12-10)

Two documents were exported from the tavern (`tavern_map_grid.png`, 70 pixel cells), each
with the same physical walls: the four walls of the bedroom east of the corridor (cells x 12
to 15, y 3 to 6) with one closed door on its west side, and one far wall at the bottom left
(x 5 to 7.1, y 20). Neither included lights. The project owner imported both into Roll20
(roll20.net, the web version in use on 2026-12-10; Roll20 shows no version number).

| Document | Grid origin | `map_origin` | Import | Grid alignment | Walls | Door | Shift |
|---|---|---|---|---|---|---|---|
| `doc-fb6e56040ca18922` | image corner (0, 0) px | (0, 0) | worked | good | good | good | — |
| `doc-4a82b4e789dd5785` | offset (21, 49) px | (−0.3, −0.7) | worked | good | good | good | none |

Lighting was not checked: the documents held no lights. The offset document's walls landed
where the corner document's did, so Roll20 honours a non-zero `map_origin`, and the
toolbox's way of writing it is confirmed for Roll20. Other tabletops remain unverified.

**Alternatives considered**: rounding a fractional cell size silently was rejected: walls
would drift from the image across the map, and the file would still pass validation.

## R10. Determinism

**Decision**:

- No randomised algorithm anywhere in core.
- Every list in an output has a defined order: by strength then identifier for candidates, by
  identifier for geometry, by document order for problems.
- Floats are rounded once, at the output boundary: 6 decimal places for cells, 3 for pixels.
- Identifiers are derived, never generated: a candidate's from its rounded endpoints, a merged
  wall's as the smallest of its sources' identifiers, an image's from its bytes.
- OpenCV thread count is fixed. PNG output uses fixed encoder settings.

**Rationale**: 6 decimal places of a cell is 0.0002 pixel at 200 pixels per cell, inside
SC-005's 0.01 pixel. Taking the smallest source identifier makes merging and combining
independent of input order, which the property tests check.

**Limit**: byte-identical images are guaranteed for one locked set of library versions, which
the lockfile and the container provide. A library upgrade may change image bytes and so image
identifiers; golden files are regenerated and reviewed when that happens.

### Area tools (tasks T057 to T061, 2026-12-10)

Readings and decisions made while building `combine_areas` and the two pipeline tests. The
project owner accepted each on 2026-12-10.

- **Clip edges at output precision.** `clip_geometry` takes the area's four edges rounded to
  6 decimals. The far edges are sums, and the sum of two values at 6 decimals is not always
  the float nearest the value meant: 0.000001 + 0.100001 is 0.10000200000000001. A cut end
  took that value, and `translate_geometry`, which works in whole millionths, returned
  0.100002 after a round trip. Hypothesis found this in the clip-then-translate test. For an
  area given at finer precision the edge moves by at most half a millionth of a cell, and
  "inside the area" is stated against the rounded edges.
- **The area rectangles are not used by `combine_areas`.** Whether two items are one is
  decided by where the items are and by which area's list each is in. FR-033 to FR-035 need
  nothing else.
- **Combining merges and joins.** data-model.md "Flow" runs no tool between combining and
  export, so `combine_areas` runs `merge_segments` and then `join_endpoints` on the whole
  map. Each area was merged and joined before, so the work left is across borders. The
  catalogue entry says so, because provenance can then report `moved` and `zero_length`.
- **One tolerance, the module's other defaults.** The request's `tolerance` is the duplicate
  tolerance, the gap bridged when merging and the joining tolerance. Merging inside
  combining uses the default offset (0.05 cell) and angle (2 degrees).
- **Doors are rejoined only on overlap.** FR-034 names walls. Two doors that touch are a
  double door and stay two. A door cut by two overlapping areas would otherwise stay two
  pieces and break SC-008, so door pieces that share at least the tolerance of their length
  on one line become one door.
- **What "the same item" means.** Two items of one kind from different areas that lie along
  each other within the tolerance, or a wall or door and a piece of it. A wall that only
  passes within the tolerance of another over its own short length is not that wall.
  Hypothesis found three cases that shaped this rule; each is kept as an explicit test.
- **Known limit, and the precondition of SC-008.** Two items of the same kind within the
  tolerance of each other that arrive in different areas become one. The round-trip test
  therefore builds originals in which no two items of a kind are within the tolerance of
  each other, as combining reads that, and which `join_endpoints` leaves alone. Walls that
  meet at a corner are allowed.
- **Six decimals in the pipeline tests.** Both pipeline tests draw positions, area corners
  and area sizes as whole millionths of a cell, the precision at which every tool returns
  positions. `translate_geometry` rounds anything finer, so the round trip is exact only at
  that precision.

## R11. Layering

**Decision**: four layers, imports pointing inward only.

1. `models`: the Pydantic input and output models. Data only.
2. `core`: pure functions from models and arrays to models and arrays. Imports `models`,
   NumPy, OpenCV, Pillow and Shapely. No file access, no FastMCP, no environment.
3. `store`: reads and writes image and document files by identifier.
4. `server` and `cli`: the two adapters. Each loads from the store, calls core, saves to the
   store.

A unit test parses the imports of every module and fails on any that point outward.

**Confirmed by the project owner on 2026-12-09**: the owner's structure says core works on "plain data" with "no
framework imports". This plan treats the Pydantic models as that plain data and lets core
import them, to avoid keeping two parallel sets of types and converting between them at every
call. Core still imports no FastMCP and does no I/O. If Pydantic counts as a framework for
this rule, core needs its own dataclasses and a mapping layer, at a cost of roughly 40 extra
types.

**Alternatives considered**: an import-checking library was rejected as a dependency a
30-line test replaces.

## R12. Command-line adapter

**Decision**: a `toolbox` command built on the standard library's `argparse`.

- `toolbox <tool> --input request.json` runs one tool and prints its output as JSON.
- `toolbox import-image <file>` puts an image in the store and prints its identifier.
- `toolbox export-image <id> <file>` and `toolbox export-document <id> <file>` copy results out.
- `toolbox export-contracts` writes the JSON Schemas; `toolbox catalogue` writes the tool
  catalogue.
- `toolbox serve` starts the MCP server.

The command line and the server register tools from the same table, so a tool cannot exist in
one and not the other.

**Alternatives considered**: Typer (0.29.3) was rejected as a dependency for what is one
sub-command per tool taking one JSON file.

## R13. Logging

**Decision**: one structured log record per tool call, always, written to standard output by
a middleware: tool name, duration in milliseconds, outcome (`ok` or the error code), and the
contract version. Arguments are not logged.

**Amended by the project owner on 2026-12-10**:

- On `internal_error` the traceback goes in a `traceback` field of that same record, never in
  a second record. A traceback may quote argument values (an exception message can include
  the value at fault). This is accepted because the toolbox receives no secrets: its inputs are
  map images, grids and geometry.
- Logs are machine-parseable: every line the server writes is one JSON object. A call record
  is `{"tool", "duration_ms", "outcome", "contract_version"}` plus `traceback` on an internal
  error. Any other record (FastMCP's, Uvicorn's startup messages) is
  `{"level", "logger", "message"}` plus `traceback` when it carries one.
- Uvicorn's access log is off: it would add a line per HTTP request.
- The middleware works in `on_request`, which every `tools/call` passes through exactly once,
  including a call FastMCP refuses before any tool runs. `invoke` itself writes no log; it hands
  the traceback to the adapter beside the error body. The command line, which keeps no call
  log, prints that traceback on standard error.

**Rationale**: this is the per-call record the owner asked for, in the place Docker collects
it. It is not the per-job LLM tracing of Principle IX, which does not apply here: this feature
makes no LLM call and has no notion of a job.

**Alternatives considered**: FastMCP's `StructuredLoggingMiddleware` and `TimingMiddleware`
were considered. Two middlewares would write two lines per call, and neither records the
toolbox's own error code, so one small middleware is used instead.

## R14. Sample maps and golden files

**Decision**: four of the project owner's own Dungeondraft exports, already used as reference
maps in the earlier `battlemap-walls` project, plus generated test images.

| Sample        | Why                                                     |
|---------------|---------------------------------------------------------|
| Tavern        | Ordinary building, drawn grid, straight walls           |
| Tavern, no grid | The "no grid found" case                              |
| Mine          | Cave: irregular rock walls, tests chains                |
| Castle keep   | Curved walls and many doors                             |

Generated images (a plain grid at a known size and offset; known straight, diagonal and curved
lines) carry SC-003, SC-005, SC-006 and SC-014, where the right answer must be known exactly.

**Confirmed by the project owner on 2026-12-09**: the four maps may be committed to this
repository. They are for testing only and must not be used to train or fine-tune a model,
which Principle II forbids in any case. The `README.md` beside them says so.

Each map is committed as its image and as its original `.dd2vtt` export. The export's walls
are the reference for the detection gate (R6), so anyone can repeat that measurement from the
repository. The reference walls are used by that one measurement script and by nothing in the
toolbox itself: scoring against ground truth stays out of scope for this feature.

Golden files hold the expected output of `propose_grids`, `detect_segments` and
`assemble_uvtt` for each sample. They are regenerated by an explicit command and reviewed as a
diff, never updated silently.

## R15. How agents will connect (not built here)

**Decision**: nothing agent-side is built. The server is proven with FastMCP's own client.

**For the agent feature**: `langchain-mcp-adapters` (0.3.2 on 2026-12-09) is LangChain's MCP
client integration and supports streamable HTTP servers. The agent service will point it at
`http://toolbox:8000/mcp`, mount the image volume, and follow `contracts/store-layout.md`.
Its exact API should be read from current documentation when that feature is planned.

**For development**: a project-level `.mcp.json` lets Claude Code connect to the running
container at `http://localhost:8000/mcp`. Claude Code cannot see images by identifier, so the
image volume is also bound to a host directory in the development Compose profile.
