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

## OpenAI and Google: not checked yet

No key was set. Their check is task T042.
