# Quickstart: Orchestrated Trace

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

How to run and check the feature once it is built. The commands are those of Features 2 and
3; what is new is named. Details of shapes are in [data-model.md](data-model.md) and
[contracts/](contracts/).

## Prerequisites

- Docker with Compose; Node 22.12 or later and `uv`, for the suites.
- For sections 4 to 7 only: a `.env` at the repository root with at least one provider's
  key (`.env.example` lists the variables).
- Laptop width: a browser window 1280 px wide or wider. No other width is checked.

## 1. The suites, offline

No key, no network to a provider, no cost.

```bash
cd tracer   && uv run pytest
cd standin  && uv run pytest
cd frontend && npm run check && npm test
```

Expected: all pass. Among the new tests are the hand-calculated cases of opening a wall
and of the tile rule (spec SC-005, SC-006), the team traced from hand-written turns, and the
single agent's three recorded traces, unchanged.

## 2. The screen against the stand-in: geometry that changes

```bash
docker compose --profile standin up -d --build standin frontend toolbox
cd frontend && npm run e2e -- --build
```

Expected: every scenario passes in both projects (1280 px, dark and light), the new
`changes` scenario among them, and the performance test with the feed at 2,000 lines
(spec SC-019).

By hand, with `scenario = "changes"` under `[standin]` in `config/lightmaps.toml`:

1. Open `http://localhost:8080`, load any sample map, confirm its grid.
2. In the Model step, see the switch "Segment the map" at the top, off. Turn it on, reload
   the page: it is still on.
3. Start the trace. Items appear with a broken line. Two move, two disappear, one wall is
   replaced by two pieces and a portal, and each of these has a line in the feed with who
   and why. Then the lines turn solid.
4. The counts in the status area equal the items on the map throughout.

## 3. The real backend, with no key

```bash
docker compose up -d --build
```

- The Simulated marker is absent and the switch is shown.
- With `agent = "single"` under `[tracer]` and a restart of `tracer`, the switch is not
  shown.
- A start without `changeable_geometry` is refused before any model call:

```bash
curl -s -X POST localhost:8080/api/v1/traces -H 'content-type: application/json' \
  -d '{"map_id": "<id of a map with a confirmed grid>", "model_id": "claude-sonnet"}'
```

Expected with the team: `409`, kind `screen_too_old`. (With a key missing, the refusal for
the key comes first.)

## 4. A real trace by the team, unsegmented

With a key, the switch off, the tavern sample map (`toolbox/samples/maps/tavern_map_grid.png`,
25 columns):

- Phases: "Reading the map", then "Walls", "Portals", "Light sources", "Reviewer", each at
  position 2 of 3, then "Checking the whole map".
- Items appear with a broken line as each role places them and turn solid when the reviewer
  accepts.
- The trace ends as completed; the download is marked complete; the file imports into
  Roll20 with everything where the screen showed it.

## 5. A real trace by the team, segmented

The same with the switch on. The tavern is cut into 4 tiles (2 by 2, 14 cells each).

- Phases read "Tile 1 of 4: Walls" and so on; positions run to 6.
- Feed lines begin with the role and the tile.
- A wall that crosses from one tile into the next is one unbroken line on the map: zoom in
  on a seam at columns 11 to 14.

## 6. Stopping and failing

- Cancel during any role: the trace is shown as cancelled within 2 seconds; every item on
  the map stays, broken lines included; the download is marked partial.
- With `budget_cap = "0.05"` under `[tracer.team.unsegmented]`: the trace stops at the cap,
  and what is on the map can be downloaded.
- With `steps_per_conversation = 1`: a role runs out of steps, the feed says which tile
  failed and why, the other roles and the reviewer still work, the trace completes, and the
  download is marked partial.

## 7. Comparing, and the record

| To compare | Set | Restart |
|------------|-----|---------|
| The single agent | `agent = "single"` under `[tracer]` | `tracer` |
| No candidate lines | `hand_over_candidates = false` under `[tracer.team]` | `tracer` |
| A stronger reviewer | `model = "claude-opus"` under `[tracer.team.roles.reviewer]` | `tracer` |

Each trace leaves one record in `data/records/` (development) or the records volume. Its
`trace` line says who traced, the tiles and each role's model; its `summary` line counts the
toolbox calls per role and per tile:

```bash
tail -n 1 data/records/<file>.jsonl | python3 -m json.tool
```

## 8. The results (User Story 6)

Run on request by the project owner, with all three keys. The traces to make, the table to
fill and where the pictures go are listed in `docs/results/orchestrated-trace/README.md`,
which this feature creates beside `docs/results/single-pass-baseline/`.
