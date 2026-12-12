# Model identifiers: the last live check (FR-062)

The check is `tracer/tests/live/test_identifiers.py`, run on request with a provider's key:

    cd tracer
    uv run pytest -m live -k identifiers -s

For each configured model it makes one call through the service's own adapter, with the
service's own tool definitions and the model's configured effort. The model is shown the
numbered first view of `toolbox/samples/maps/tavern_map_grid_no_light.png` and asked for the
cells of the red brick fireplace, which a person read as columns 19 to 21, rows 8 to 9.33. A
pass means: the identifier is offered, the model was shown the image, it called a tool, and
it read the numbered edges.

## Anthropic: checked 2026-12-12, all three pass

| Configured model | Identifier | Effort | Offered | Image and tool | Region asked for | Outcome |
|------------------|------------|--------|---------|----------------|------------------|---------|
| `claude-haiku` | `claude-haiku-5-5` | low | yes | yes | x 19, y 8, 2 by 2 | pass |
| `claude-sonnet` | `claude-sonnet-5-5` | low | yes | yes | x 19, y 8, 2 by 2 | pass |
| `claude-opus` | `claude-opus-5-5` | low | yes | yes | x 19, y 8, 2 by 2 | pass |

All three read the numbered edges: each gave the fireplace's left, top and right lines
exactly, and a bottom line one row below the fireplace's lower edge, which lies between two
lines.

**Found by this check.**

- The first run failed for every model with a 400: "The compiled grammar is too large ...
  Simplify your tool schemas or reduce the number of strict tools." Thirteen strict tools
  are more than the provider compiles; the first six passed, the first seven did not. The
  adapter now sends as strict only the five tools that write the result or end work
  (`commit_walls`, `commit_portals`, `commit_lights`, `end_phase`, `finish`). The check then
  passed, on its second run.
- The installed SDK (2.20.0) sends the API key as a bearer token.

**Requests with many images** (research R8, R15). A request with 21 images of 2000 px, the
configured `model_image_max_px`, was answered (`claude-haiku-5-5`). No stricter limit for
each image was met: 21 images of 2001 px, 21 of 2600 px and 101 of 2600 px in one request
were answered too. An image counts about 4,760 to 5,100 tokens whatever its size above
2000 px, so the provider reduces larger ones itself.

**Prices**, input and output, per million tokens, standard tier, read on
<https://platform.claude.com/docs/en/about-claude/pricing> on 2026-12-12. They are the
prices in `config/lightmaps.toml`.

| Model | Input | Output |
|-------|-------|--------|
| Claude Haiku 5.5, prompts up to 100,000 tokens | 0.10 USD | 0.50 USD |
| Claude Sonnet 5.5 | 2.00 USD | 10.00 USD |
| Claude Opus 5.5 | 4.00 USD | 20.00 USD |

## OpenAI: checked 2026-12-12, all three offered

| Configured model | Identifier | Effort | Offered | Image and tool | Region asked for | Outcome |
|------------------|------------|--------|---------|----------------|------------------|---------|
| `openai-luna` | `gpt-6-luna` | low | yes | yes | x 19, y 8, 2 by 2 | pass |
| `openai-terra` | `gpt-6.1-terra` | low | yes | yes | first run x 18, y 8, 3 by 2; second run x 19, y 8, 2 by 2 | fail, then pass |
| `openai-sol` | `gpt-6.2-sol` | low | yes | yes | x 19, y 8, 2 by 2 | pass |

The check ran twice, because the first run's lines were not kept. In the first run Terra
put the fireplace's left side one column too far left; Luna and Sol passed both times. So
all three identifiers are offered and take an image and the tools; Terra at low effort does
not read the numbered edges reliably.

**Found before the check, by small live calls** (research R4, "OpenAI, as run").

- Until the afternoon of 2026-12-12 every call was answered 429, `insufficient_quota`: the
  account had no credit. The adapter classes that as rejected, not as a rate limit.
- All thirteen tools as strict are a 400; the adapter sends as strict the same five tools
  as the Anthropic one.
- `gpt-6.2-sol` takes the levels `low` to `max`; `none` and `minimal` are a 400.
- The provider's list also holds `gpt-6.3-astra`, of another family; no newer Sol, Terra or
  Luna is listed.

## Google: checked 2026-12-12, both pass

| Configured model | Identifier | Effort | Offered | Image and tool | Region asked for | Outcome |
|------------------|------------|--------|---------|----------------|------------------|---------|
| `gemini-hydrogen` | `gemini-4-hydrogen` | low | yes | yes | x 19, y 8, 2 by 2 | pass |
| `gemini-neon` | `gemini-4-neon` | low | yes | yes | x 19, y 8, 2 by 2 | pass |

The check needs a key of the paid tier. On the free tier `gemini-4-neon` is not offered
(429, "limit: 0 input tokens per minute") and `gemini-4-hydrogen` is limited to 20 requests
a day.

**Found before the check, by small live calls** (research R4, "Google, as run").

- `gemini-4-hydrogen` rejects the thinking level `minimal`; `low` and `medium` were accepted.
- `gemini-4-neon` accepts the thirteen tool schemas as defined and gives several requests in
  one answer. It leaves the request that was being written out of a cut-short answer; the
  adapter had dropped the last whole request of such an answer and now keeps it.
- The pricing page says of the free tier that what is sent is used to improve the
  provider's products. On the free tier only two drawn squares were sent; no map was.

## Effort of the strongest models, from real traces (2026-12-12)

`openai-sol` and `gemini-neon` are set to `medium`: at that level each traced the tavern and
the castle sample maps to the end with closer looks and portals, so no trace at `high` was
made (`docs/results/single-pass-baseline/README.md`, traces 10 to 13). The other three
models of the two providers are still at `low` and have traced nothing.

## Prices of the five, read 2026-12-12

Input and output, per million tokens, standard tier; they are the prices in
`config/lightmaps.toml`. OpenAI: <https://developers.openai.com/api/docs/pricing>, prompts up
to 272,000 tokens. Google: <https://aistudio.google.com/docs/pricing>, paid tier.

| Model | Input | Output |
|-------|-------|--------|
| `gpt-6-luna` | 0.10 USD | 0.50 USD |
| `gpt-6.1-terra` | 1.00 USD | 5.00 USD |
| `gpt-6.2-sol` | 2.00 USD | 10.00 USD |
| `gemini-4-hydrogen` | 1.50 USD | 7.50 USD |
| `gemini-4-neon` | 3.00 USD | 15.00 USD |
