# Feature 1: UI decisions and /speckit.specify prompt

Agreed in the UI design session on 2026-12-10. Visual reference: the "VTT Lightmap Tracer workspace" design canvas (https://claude.ai/artifact/Pii1ZuXJjbkW5qnCaCxpJN).

## Decisions

**Layout**

* One workspace screen: map as the main area, panel on the right with four accordion steps (Map image, Grid, Model, Export).
* The panel holds only settings and actions. Progress, results and model thinking sit beneath the map.
* Top bar: app name, provider key status chips, light/dark toggle. No API keys button or screen.
* Light and dark themes from one set of tokens.
* Terms: walls, portals (not doors), light sources.

**Grid**

* The app proposes a grid (Detected or Estimated) and pre-fills columns.
* The user types columns; rows and cell size follow from the image (square cells). User value wins.
* Exact-fit column/row pairs offered as one-click suggestions.
* If the value doesn't fit, crop from right and bottom with the user's consent, less than one cell per axis, no preview. Larger crop needed: refuse and suggest the nearest usable value.
* Original file never modified; the cropped image is traced and exported.
* No grid offsets in Feature 1.

**Model**

* Radio buttons grouped by provider, last used preselected.
* Claude: Haiku, Sonnet, Opus. OpenAI: Luna, Terra, Sol. Gemini: Hydrogen, Neon. Latest version of each; exact model IDs verified in the plan.
* Providers without a key stay listed but disabled.
* Checkbox "Show tool calls in the thinking feed", on by default.
* Start trace becomes Cancel trace while running; model list locked during a trace.
* Budget cap is not shown in the UI; it is a configuration option.

**Trace and feed**

* Status strip beneath the map: named phase, position, model, progress.
* Thinking feed: provider-available reasoning plus tool calls; stays open after the trace.
* Geometry appears on the map as it is placed.
* Cancel stops the trace only; placed geometry and the feed are kept.
* Failure or reaching the cap behaves like cancel, with the reason shown.
* Partial results can be exported with an "incomplete trace" warning; the file must still validate.

**Configuration**

* No hard-coded sizes or limits. One external configuration read before the applications start (for example a .env file), with defaults, changeable without rebuilding.
* Each setting defined once and applied everywhere, including the toolbox (maximum image dimension is shared).
* Suggested defaults: formats PNG/JPG/WebP, max dimension 8,192 px, max file size 25 MB, max columns 60, budget cap $2.00, tool calls shown, dark theme.

**Defaults chosen by Claude, not yet explicitly confirmed by Tal**

* Confirmation on replace or re-trace only when a result is unexported.
* No clipboard paste.
* Only the last model, tool-call checkbox and theme survive a reload.
* Light sources are in Feature 1's scope.

