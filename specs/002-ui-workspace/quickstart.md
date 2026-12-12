# Quickstart: UI Workspace

How to run the workspace and check that it works. The contract is described in
[contracts/workspace/v1/README.md](../../contracts/workspace/v1/README.md) and the data in
[data-model.md](data-model.md); this guide does not repeat them.

## Prerequisites

- Docker with Docker Compose.
- For the tests: Node 22.12 or later, uv 0.13.13 and Python 3.12.
- No API key. No network access once the images are built and Chromium is installed for
  the end-to-end tests.

## 1. Start

```bash
docker compose up --build
```

Open <http://localhost:8080>. Expected: the workspace in the dark theme, a drop zone that
states "PNG, JPG, or WebP", "8,192 px" and "25 MB", a "Simulated" marker in the top bar, and
three provider indicators.

## 2. The whole flow by hand

Use any map in `toolbox/samples/maps/` (1750 by 1750 pixels).

| Step | Do | Expect |
|------|----|--------|
| 1 | Drop `tavern_map_grid.png` on the drop zone | The map appears; the header shows its name and 1750 × 1750 px; step 2 opens |
| 2 | Read the Grid step | "Detected", columns filled in, the overlay drawn |
| 3 | Type 25 | 25 rows, 70 px cells, "fills the image exactly" |
| 4 | Type 26 | Cell 67 px, 26 rows, a crop of 8 px on the right and 8 px at the bottom, offered for consent with a box to tick ("Crop the image to fit this grid") |
| 5 | Type 25 again and choose Confirm grid | The grid is confirmed; Start trace becomes available once a model is chosen |
| 6 | Choose a model, then Start trace | The button becomes Cancel trace; phase, position and model appear under the map; geometry arrives on the map and feed lines in step 5, Tracing, at the bottom of the panel, over about 30 seconds |
| 7 | Wait for the end | Counts, elapsed time and cost under the map; the Export step opens and says the file is a fixed sample |
| 8 | Choose the download | A `.dd2vtt` file named after the map is saved |
| 9 | Reload | No leave confirmation; the workspace opens empty, with the same theme, the tool-call setting and the model marked "last used" |

## 3. The six scenarios

The scenario is a setting. Change it, restart the stand-in, reload the page:

```bash
# in config/lightmaps.toml, under [standin]:  scenario = "failure"
docker compose restart standin
```

| `scenario` | Expect |
|------------|--------|
| `success` | A completed trace |
| `failure` | The trace stops partway with a plain-language reason; what was placed stays; Export shows "incomplete trace" |
| `capped` | As `failure`, with the reason that the budget for one trace was reached |
| `no-key` | One provider's indicator shows its key is missing; its models are listed and cannot be chosen |
| `estimated-grid` | The Grid step says "Estimated" |
| `rejected-upload` | Any image is rejected with a named reason; nothing is loaded |

A setting the stand-in cannot use stops it: set `scenario = "nope"`, restart, and
`docker compose logs standin` names the file and the setting.

## 4. A limit follows the configuration

```bash
# in config/lightmaps.toml, under [workspace]:  max_file_size_mb = 1
docker compose restart standin
```

Reload: the drop zone says 1 MB, and a 2 MB image is rejected with a message that says 1 MB.
Nothing was rebuilt (FR-084, SC-004). Put the value back.

## 5. Tests

```bash
# Stand-in: unit and contract tests, offline
cd standin && uv sync --frozen && uv run pytest

# Screen: grid module, state machine, preferences, components, contract drift; offline
cd frontend && npm ci && npm run check && npm test

# The stand-in's sample file passes the toolbox's validation
cd toolbox && uv run pytest tests/contract/test_standin_sample.py

# End to end: every scenario and every user story, at 1280 pixels, in both themes,
# with accessibility checks. Starts and restarts the containers itself.
cd frontend && npx playwright install chromium   # once
npm run e2e
```

Expected: everything passes with the network unplugged and no key set, but one test: the
performance test of `e2e/stories/performance.spec.ts` (5,000 feed lines) does not finish its
scroll in the panel's width; see plan.md, "Deferred to project end". The whole run is two
projects, 1280 px dark and light, and takes about 28 minutes, 10 of them that test's timeout;
about 18 without it (`npm run e2e -- --grep-invert performance`). A narrow run:
`npm run e2e -- --grep shell`.

## 6. Checks done by hand

These cannot be fully automated and are recorded in the feature's task list when done.

| Check | How | Passes when |
|-------|-----|-------------|
| Keyboard only (SC-011, constitution XIII) | Unplug the mouse. Run section 2 at 1280 pixels wide, in each theme, loading the map with the file picker | Every step completes; the focused control is always visibly marked; confirmations can be answered and dismissed |
| Greyscale (SC-012) | With geometry on the map, switch the display or the browser's rendering to greyscale | Walls, portals and light sources are still told apart, on the map and in the legend |
| Connection lost | During a trace: `docker compose restart frontend`, which drops the stream and leaves the stand-in running | The trace is shown as failed with "connection lost"; geometry and feed stay; `docker compose logs standin` shows the trace was stopped. Start trace then runs a new trace on the same map, with no reload |
| Backend restarted | With a map loaded: `docker compose restart standin`, then Start trace | The screen says the backend no longer has the map and offers to load it again; no reload is needed |
| Leaving (FR-097) | Reload during a trace, then with a result not downloaded, then after downloading | Asked to confirm in the first two cases only |
| Simulated marker (SC-016), alone | Run each of the six scenarios at 1280 pixels wide and look for the marker in every state passed through | The "Simulated" marker is visible in every state without scrolling |
| Simulated marker (SC-016), one observer | Show a finished simulated trace to one person who has not used the workspace and ask only "Is this result real?" | They answer that it is simulated, without being pointed to the marker |
| First use (SC-001) | Give someone a map and no instructions | A downloaded file in under 3 minutes, not counting the trace |

## 7. For Feature 3

The contract tests in `standin/tests/contract/` address the backend only through HTTP. To
check another backend, start it behind the network alias `backend` in place of the stand-in
and run them against it; the screen is not rebuilt (SC-014).
