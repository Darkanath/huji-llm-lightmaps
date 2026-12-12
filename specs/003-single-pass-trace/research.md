# Research: Single-Pass Trace

**Date**: 2026-12-12 | **Plan**: [plan.md](plan.md)

Every item below was read in current documentation or tried in a scratch project on
2026-12-12 (Python 3.12, uv 0.13.13). "Tried" means code was run and the result is quoted.
"Read" means documentation only. No provider key was available, so nothing here was run
against a real provider; what that leaves unproven is listed in [R15](#r15-what-is-not-yet-proven).

## R1. Versions

Resolved by `uv add` on 2026-12-12 and pinned exactly, as the toolbox and the stand-in do.

| Package | Version | Why it is there |
|---------|---------|-----------------|
| fastapi | 0.167.0 | The HTTP layer. Same as the stand-in |
| pydantic | 2.14.4 | Contract models, action shapes, settings. Same as the stand-in |
| uvicorn | 0.56.0 | The server. Same as the stand-in |
| pillow | 13.0.0 | Reading, checking and cropping the map; reducing images for the model. Same as the stand-in |
| langgraph | 1.3.3 | The agent graph (constitution, Principle IV). Brings langchain-core 1.9.4, which is not used directly |
| anthropic | 2.20.0 | Anthropic adapter |
| openai | 3.68.0 | OpenAI adapter |
| google-genai | 3.9.0 | Google adapter |
| mcp | 2.3.0 | The client of the toolbox's MCP server |
| httpx | 0.29.0 | Already required by the three SDKs and by mcp; not used directly outside tests |

Development only, the stand-in's set: pytest 9.2.0, pytest-asyncio 1.5.0 (as the toolbox),
jsonschema 4.26.0, openapi-spec-validator 0.9.0, datamodel-code-generator 0.111.0, ruff
0.17.6, pyright 1.1.414.

**Alternatives considered**: sse-starlette (rejected in Feature 2's R6, FastAPI has its own);
the fastmcp client 4.2.9 (works, but it is a server framework with a client attached; the
official `mcp` client is smaller and is what R6 tried); LangChain's provider wrappers (R5).

## R2. LangGraph 1.3.3

**Decision**: a `StateGraph` over a typed state, run as one asyncio task; contract events go
straight into the trace's own queue; the graph is stopped by cancelling its task.

**Tried**: a graph with a `TypedDict` state (one field with a reducer), one node looping
through a conditional edge three times, each pass sleeping in place of a model call.

- *Typed state*: `StateGraph(State)` with `TypedDict` and `Annotated[list, operator.add]`
  compiles and runs. A Pydantic model is accepted as state too.
- *Events as they happen*: `graph.astream(input, stream_mode=["custom", "updates"])` yields
  `(mode, chunk)` pairs; a node writes custom chunks through
  `langgraph.config.get_stream_writer()`. The first custom chunk arrived 0.01 s after the
  start, each later one when it was written, not at the end of the node.
- *Cancelling*: cancelling the asyncio task that consumes `astream` raised
  `CancelledError` in the consumer 0.001 s later, in the middle of a node's `await`. The
  chunks written before the cancel had been delivered; nothing after it was.

**Consequences for the design**:

- The agent does not need LangGraph's stream. Nodes put contract events on the trace's
  queue themselves, so `seq` is assigned in one place whatever the graph does. `astream` is
  not used; the graph is run with `ainvoke`.
- A loop of nodes counts against LangGraph's `recursion_limit`. It is set from the
  configuration (step limit and number of phases) when the graph is invoked, so the step
  limit, not LangGraph's default, ends a long trace.
- No checkpointer: a trace is held in memory and cannot be resumed (spec FR-050).

## R3. Abandoning a model call in flight

**Decision**: one stop mechanism: cancel the task that runs the graph. This abandons a
provider call in flight for all three SDKs.

**Tried**: a local server that accepts a request and never answers. Each SDK's async client
was pointed at it, a call was started, and its task was cancelled after one second.

| SDK and call | Result of `task.cancel()` | Time to stop | Server saw the connection close |
|--------------|---------------------------|--------------|---------------------------------|
| anthropic `AsyncAnthropic.messages.create` | `CancelledError` | 0.9 ms | yes |
| openai `AsyncOpenAI.responses.create` | `CancelledError` | 0.6 ms | yes |
| google-genai `client.aio.models.generate_content` | `CancelledError` | 1.2 ms | yes |
| google-genai `client.aio.interactions.create` | `CancelledError` | 0.9 ms | yes |

The connection closing is what tells the provider to stop; whether a provider still bills an
abandoned call is the provider's matter (spec, Edge Cases).

**Timeouts, tried** with a 1.5 s timeout and no SDK retries against the same server:

| SDK | How the timeout is given | Raised after 1.5 s |
|-----|--------------------------|--------------------|
| anthropic | `timeout=` on the call, seconds | `anthropic.APITimeoutError` |
| openai | `timeout=` on the call, seconds | `openai.APITimeoutError` |
| google-genai, Interactions | `timeout=` on the call, seconds | `google.genai._interactions_errors.APITimeoutError` |
| google-genai, `generate_content` | `HttpOptions(timeout=)`, **milliseconds** | `httpx2.ReadTimeout`, not an SDK error |

Each client is built with `max_retries=0`: the number of retries is a setting of this
service, counted in one place, not three.

**Corrected at T041 (2026-12-12)**: the google-genai client has no `max_retries`. Its
Interactions calls are tried five times by default, with backoff
(`http_options.retry_options`; `_RETRY_ATTEMPTS = 5`), and a 429 that could never pass was
seen as a call that hung for minutes. The adapter builds its client with
`HttpRetryOptions(attempts=1)`. The same call also continues a cut-short answer by itself
with further requests (`automatic_continuation`, on by default); the adapter turns that off,
so that one call is one request, and with it off the `timeout=` of the table above is the
whole call's.

## R4. The three providers

Read in each provider's documentation and checked against the installed SDK's types.

### Model identifiers and prices

| Configured model | Provider identifier | Input | Cached input | Output | Source |
|------------------|---------------------|-------|--------------|--------|--------|
| `claude-haiku` | `claude-haiku-5-5` | 0.10 | 0.01 (to confirm) | 0.50 | Claude API reference, cached 2026-11-03 |
| `claude-sonnet` | `claude-sonnet-5-5` | 2.00 | 0.10 | 10.00 | same |
| `claude-opus` | `claude-opus-5-5` | 4.00 | 0.20 | 20.00 | same |
| `openai-luna` | `gpt-6-luna` | 0.10 | 0.01 | 0.50 | developers.openai.com models and pricing pages |
| `openai-terra` | `gpt-6.1-terra` | 1.00 | 0.05 | 5.00 | same |
| `openai-sol` | `gpt-6.2-sol` | 2.00 | 0.10 | 10.00 | same |
| `gemini-hydrogen` | `gemini-4-hydrogen` | 1.50 | 0.075 | 7.50 | aistudio.google.com/docs models and pricing pages |
| `gemini-neon` | `gemini-4-neon` | 3.00 | 0.15 | 15.00 | same |

USD per million tokens, standard tier.

- "Latest version" is not one number per provider. OpenAI's newest Sol is 6.2, its newest
  Terra 6.1 and its newest Luna 6; `gpt-5.6-*` and `gpt-6-sol`, `gpt-6.1-sol` are older.
  The OpenAI identifiers were taken from the documentation's page addresses and the pricing
  table, which agree.
- Prices change with the size of the prompt: Claude Haiku 5.5 costs 0.50 / 2.50 above
  100,000 prompt tokens; every OpenAI model above doubles its input price and raises its
  output price by half above 272,000 input tokens. Gemini 4 has no threshold. These
  higher prices are not modelled: the cost shown is an estimate from the standard prices
  (owner's decision, 2026-12-12; FR-066).
- Anthropic cache writes cost 1.25 times the input price. From 2027-01-12 Gemini 4 cache
  writes cost 1.25 times input and reads 0.05 times.
- **This is verification by documentation only.** The check the spec requires (FR-062),
  against each provider with a key, is a marked test run on request; its first run is part
  of step 2 (Anthropic) and step 4 (OpenAI, Google) of the order of work.

### What each adapter sends and receives

| | Anthropic | OpenAI | Google |
|---|---|---|---|
| Call | `messages.create` | `responses.create`, `store=False` | `interactions.create`, `store=False` |
| Image in a user turn | `{"type": "image", "source": {"type": "base64", "media_type", "data"}}` | `{"type": "input_image", "image_url": "data:<type>;base64,<data>", "detail"}` | an image block with base64 `data` |
| Tool definition | `name`, `description`, `input_schema`; `strict: true` on the five tools that write the result or end work (below) | `{"type": "function", "name", "description", "parameters", "strict"}`; `strict` true on the same five tools (see "OpenAI, as run") | `{"type": "function", "name", "description", "parameters"}` |
| Tool request in the answer | `tool_use` block: `id`, `name`, `input` | `function_call` output item: `call_id`, `name`, `arguments` (JSON text) | `function_call` step: `id`, `name`, `arguments` |
| Tool result, with images | `tool_result` block; `content` takes text and image blocks; `is_error` | `function_call_output`; `output` takes text and `input_image` items (SDK type confirmed) | `function_result`; `result` takes text and image blocks (PNG, JPEG, WebP) |
| Forcing a tool call | Not possible on Opus 5.5 and Sonnet 5.5 (`tool_choice` `any`/`tool` is a 400) | Not used | `tool_choice` modes exist; not used |
| Usage | `usage.input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens` | `usage.input_tokens` (what was read from the cache and what was written to it included), `input_tokens_details.cached_tokens` and `.cache_write_tokens`, `output_tokens` (reasoning included) | `usage` totals, with thought tokens counted and billed as output |
| Refusal | `stop_reason == "refusal"`, HTTP 200 | an incomplete response with the reason `content_filter`, a `refusal` part in the answer, or an error with the code `content_policy_violation`; none was seen | not known: the Interactions types have no finish reason (see "Google, as run") |
| What must go back unchanged next turn | the assistant content, thinking blocks included | the output items, reasoning items included (they carry `encrypted_content` by default) | every model step, `thought` steps included |

**The conversation is append-only, for all three.** Anthropic's current models check that
the system prompt, the tool list and every earlier message are byte-identical to when a
thinking block was produced; a mismatch may be a 400. OpenAI and Google require the
reasoning items and thought steps to be resent exactly as received. So:

- The system prompt and the tool list are fixed for the whole trace. A phase's prompt is
  appended as a new message when the phase starts; it never replaces the system prompt.
- Each adapter returns, with every answer, an opaque *continuation*: the provider's own
  items for that turn. The agent stores it and hands it back untouched. Nothing outside the
  adapter looks inside it.
- Nothing is ever removed from the history, images included. The step limit and the image
  size (R7) bound its growth; prompt caching (automatic on OpenAI, `cache_control` at the
  top level on Anthropic) makes resending it cheap, which is why cached tokens are priced.

**Google, as run** (T041, 2026-12-12, `gemini-4-hydrogen`; before this the column above was
read, not run). The call, the image block, the tool definition, the tool request, images in
a function result and resending every model step are as the table says. What the table did
not say, or said wrongly:

- *Usage*: `total_input_tokens` (the prompt, its cached part included),
  `total_cached_tokens`, `total_output_tokens` **without** the thoughts, and
  `total_thought_tokens` beside it; `total_tokens` is their sum. The adapter gives input less
  cached, cached, and output plus thoughts. No cached token was reported in the calls made,
  so "cached is inside input" is read from the SDK's field descriptions, not seen.
- *The answer's status*: `requires_action` when the model asked for a tool, `completed`
  otherwise. A thought step carries a `signature`, and a `summary` only when
  `thinking_summaries` is `auto`; left out, no summary comes.
- *A tool result* is a step `function_result` with `call_id`, `name`, `result` (a list of
  image and text blocks) and `is_error`.
- *A key that is not accepted* is answered 400, not 401, with a body that is a list and
  whose details give the reason `API_KEY_INVALID`. An unknown model is a 404.
- *Refusal*: the Interactions types hold no finish reason and no block reason, and none was
  seen. The adapter classes nothing as refused; a declined request would end the trace as a
  provider error (R15).
- *Retries and continuation* are on by default in the SDK and are turned off (R3).
- *`gemini-4-neon`, with the thirteen real tool schemas* (T042, 2026-12-12, a key of the
  paid tier): the schemas are accepted as defined, `$ref` included; three requests came in
  one answer, each a step of its own, and three results with a picture each were read. A
  cut-short answer has the status `incomplete` and a `continuation_token`; **the request
  that was being written is not in it**, so its last request is a whole one. The adapter had
  dropped that request and now keeps it. A thought cut short has an empty `signature` and is
  accepted when sent back.
- *Levels*: `gemini-4-hydrogen` rejects `minimal` (a 400). The registry still lists the
  SDK's five levels; which a model takes is the provider's to say.
- *The free tier*: `gemini-4-neon` is not offered on it (429, "limit: 0 input tokens per
  minute"), and `gemini-4-hydrogen` is limited to 20 requests a day, fewer than two traces
  need. Answers took 2 to 80 seconds for the same small request, and two of nine failed
  (a 503 "high demand", a timeout).
- `generate_content` still serves Gemini 4.

**OpenAI, as run** (T040, 2026-12-12, `gpt-6.2-sol`; before this the column above was read,
not run). The call with `store=False`, the image part, the tool request (`call_id`, `name`,
`arguments` as JSON text), pictures in a `function_call_output` and resending every output
item are as the table says. What the table did not say, or said wrongly:

- *Strict tools*: all thirteen as strict are a 400, `invalid_function_parameters`: "required
  must include declared property". A strict schema must require every property, and the
  tools have optional ones. The five tools that write the result or end work are accepted as
  strict with their schemas as defined; the others are sent with `strict` false. With no
  tool strict the thirteen schemas are accepted as they are.
- *Usage*: `input_tokens` holds `cached_tokens` and `cache_write_tokens` both (3479 input,
  of which 3304 read from the cache and 164 written to it). The adapter gives input less
  both. The provider cached the tools and the prompt from the second call on, without being
  asked.
- *Reasoning*: with `store=False` a reasoning item comes with `encrypted_content` only when
  `include: ["reasoning.encrypted_content"]` is sent; the adapter sends it. Its `summary` is
  a list of `summary_text` parts, and is often empty even when `summary: "auto"` is asked.
- *A cut-short answer* has the status `incomplete` and `incomplete_details.reason`
  `max_output_tokens`; the request that was being written is its last item, with the status
  `incomplete` and arguments that end mid-way. Left out, what stood before it (a reasoning
  item included) is accepted on the next call. A request whose result is missing is a 400.
- *Levels*: `gpt-6.2-sol` takes `low`, `medium`, `high`, `xhigh` and `max`; `none` and
  `minimal` are a 400.
- *Pictures*: with `detail: "high"` a picture of 2400 px counted 2963 tokens, with
  `"original"` 5152; one of 1568 px counted 2197 with either. So `high` makes a picture of
  the configured largest size (2000 px) smaller, and the adapter sends `original` (R8).
- *Errors*: a wrong key is a 401, `invalid_api_key`; an unknown model a 404,
  `model_not_found`; an account without credit a 429 whose type is `insufficient_quota`,
  which the adapter classes as rejected, since waiting does not cure it.
- *Refusal*: none was seen; the three shapes of the table are read from the SDK's types.

**Not every Anthropic tool can be strict** (found at T032, 2026-12-12). With all thirteen
tools strict the provider answers 400, "The compiled grammar is too large ... Simplify your
tool schemas or reduce the number of strict tools"; the first six tools passed, the first
seven did not, and making every property required did not help. The adapter therefore sends
as strict only `commit_walls`, `commit_portals`, `commit_lights`, `end_phase` and `finish`,
with the bounds a strict schema may not hold moved into the description by the SDK's
`transform_schema`; the other tools go with their schemas as defined. The service checks
every answer itself (FR-025), so nothing rests on the provider's check.

**Fallback models are not used.** Anthropic recommends a server-side fallback on refusal.
The spec says the model is the one the user chose and that a refusal ends the trace as
failed, so a refusal is reported, not rerouted.

### Reasoning: what is returned, and what leaving it out saves

| | Can thinking be turned off | Summary of reasoning | Default when nothing is asked |
|---|---|---|---|
| Claude Opus 5.5 | No (`disabled` is a 400) | `thinking: {"type": "adaptive", "display": "summarized"}` | Thinks; text omitted |
| Claude Sonnet 5.5 | Only as `{"type": "between_tools"}` | same | Thinks; text omitted |
| Claude Haiku 5.5 | `disabled` at effort `high` or below | same | Thinks; text omitted |
| GPT-6.x Sol, Terra, Luna | `gpt-6.2-sol` rejects effort `none`; others model-dependent | `reasoning: {"summary": "auto"}` | Reasons at `medium`; no summary |
| Gemini 4 Hydrogen, Neon | No; levels `minimal`, `low`, `medium`, `high`, `xhigh` (as the installed SDK's types list them, and as the registry holds them), default `high` | `thinking_summaries: "auto"` | Thinks at `high` |

**Finding that bears on FR-085.** A reasoning *summary* costs nothing extra: all three
providers bill the full reasoning whether or not a summary is returned (Anthropic: "display
controls visibility only"; Google: "pricing is based on the full thought tokens ... despite
only the summary being output"; OpenAI: reasoning tokens "are billed as output tokens").
Leaving the summary out, which is what the setting of FR-085 does, therefore hides text and
saves no money. What saves money is the *effort* level, and on most of the eight models
reasoning cannot be switched off at all. The plan therefore has two settings (see plan.md,
"Reasoning and effort"): the spec's one switch for requesting summaries, off by default, and
an effort level per model.

**Notes cannot rely on visible text.** On Opus 5.5 and Sonnet 5.5 the text a model writes
between tool calls comes back as progress-update thinking blocks, empty by default. So the
model's note is asked for as an argument of every action, where every provider returns it
(plan.md, "Actions").

## R5. Official SDKs, not a wrapper

**Decision**: the three official SDKs, called directly from three adapters.

**Rationale**: what the adapters must handle is exactly where a wrapper is thinnest: the
opaque continuation of each provider (R4), usage with cached tokens, summaries on or off,
effort, images inside tool results, and a refusal that is a stop reason on one provider and
an error on another. Each of these was found in the SDK's own types in one sitting. A
wrapper would add three packages and one more place where a new model's behaviour has to
arrive before it can be used.

**Not done**: the LangChain wrappers were not installed and tried. The decision rests on the
SDKs being sufficient and small, not on a measured shortcoming of the wrappers.

## R6. The MCP client for the toolbox

**Decision**: the official `mcp` client 2.3.0 over streamable HTTP, one session held by the
client for as long as it works: opened by the first call, used by every later call one at a
time, and opened again after a call was abandoned, timed out or lost its connection (T018).

**Tried** against the toolbox started from its own project on a temporary store:

- `mcp.client.streamable_http.streamable_http_client(url)` gives the two streams for
  `mcp.ClientSession`. In 2.x the result fields are snake_case: `server_info`, `is_error`,
  `structured_content`. (The names from memory, `serverInfo` and `isError`, failed.)
- `initialize()` reported `lightmap-toolbox 0.1.0`; `list_tools()` returned the 14 tools.
- `call_tool("propose_grids", {...})` answered in 0.45 s with `structured_content` holding
  the output object.
- A tool error is a normal result with `is_error` true and one text item whose text is the
  five-field JSON the catalogue documents (`code`, `field`, `message`, `accepted`,
  `remedy`). It is not an exception.
- Cancelling a call's task raised `CancelledError` in 0.2 ms, and the same session answered
  the next call. So the stop mechanism of R3 covers toolbox calls too.
- **Found in T018**, with a server whose tool hangs: cancelling only the call's task returns
  at once but leaves the tool running in the server and the transport's reader of the
  response open in this process. So the client closes the session with the call (it sends
  nothing on leaving, `terminate_on_close=False`): the connection closes, the server sees the
  caller go and stops the tool, and no task of the call is left here. That took 1 to 2 ms.
  The same is done after the timeout and after a lost connection; the next call opens a new
  session, so a restarted toolbox is found again.
- The session's context managers must be left by the task that entered them, while calls
  come from several tasks, so the client holds the session in one task of its own.
- What is not a tool's error and not a result: a server that is not there fails the opening
  with a connection error (unreachable); a server that dies during a call gives
  `MCPError(-32000, "Connection closed")` (unreachable); a name that is no tool and a tool
  that raised give `is_error` true with plain text instead of the five-field JSON (a reply
  outside the contract, its own error class). The timeout is measured on the injected clock
  and covers the opening of the session.
- The toolbox accepts the host names `toolbox` and loopback (`TOOLBOX_ALLOWED_HOSTS`), which
  is what this service uses inside Compose and in tests.

## R7. The store shared with the toolbox

**Decision**: this service implements the documented layout itself and runs as the same
user as the toolbox. The toolbox does not change.

**Read** in `specs/001-agent-toolbox/contracts/store-layout.md` (contract 0.1.0) and in
`toolbox/src/toolbox/store/{ids,files,images}.py`, `toolbox/Dockerfile`, `compose.yaml` and
`compose.dev.yaml`:

- The store is the Compose volume `lightmap-data`, mounted at `/data` in every container
  that uses it. Images are `/data/images/img-<16 hex>.<ext>`; documents are
  `/data/documents/doc-<16 hex>.dd2vtt`.
- An identifier is the prefix and the first 16 hexadecimal digits of the SHA-256 of the
  file's bytes. The extension is `png`, `jpg` or `webp`, by the file's real type.
- Writing: if `<identifier>.*` exists, stop; otherwise write to `.tmp-<random>` in the same
  directory, flush, and rename. Files are never changed afterwards.
- Reading: the one file matching `<identifier>.*`; a reader may check the bytes against the
  identifier and treats a mismatch as missing.
- "The original map is stored by whichever container receives the upload." The layout
  document names an agent service as the writer of uploads and the reader of derived images
  and documents. That is this service.
- The toolbox's image runs as uid 10001 and owns `/data`. Files it writes are readable by
  all and writable by their owner.
- Two writers of identical bytes may both find the file absent and both rename. The second
  rename replaces the file with the same content under the same name, so it is harmless; the
  rule "never changed" holds in effect, not strictly (the inode may change).

**How this service uses it**:

| Moment | What it does |
|--------|--------------|
| A map is submitted | Writes the original's bytes as an image, for the grid measurement (`propose_grids`) |
| A grid is confirmed | Writes the working image (the original's bytes when there is no crop; the cropped image, encoded in the original's format, when there is) and keeps its identifier for the trace |
| A tool returns an image | Reads `/data/images/<image_id>.*`, checks the bytes against the identifier, and gives the image to the model |
| Export | Calls `assemble_uvtt` with the working image's identifier, then `validate_uvtt`, then reads `/data/documents/<document_id>.dd2vtt` and returns its bytes |

**Tried**: a file written by this procedure from a scratch script was accepted by
`propose_grids`, `crop_region` and `overlay_geometry`; the image `crop_region` returned was
read back from `images/` and its bytes matched its identifier.

**Permissions**: this service's image creates the same user, uid 10001, and owns `/data` and
`/records`, so either container may be the first to initialise the volume. Under
`compose.dev.yaml` both services run as the developer's own user, as the toolbox already
does there.

**Removing old files** is outside the layout contract and outside this feature (spec,
Assumptions).

## R8. What the model is shown

Read in each provider's documentation.

| Provider | Largest image as sent | What it does with a larger one | Tokens |
|----------|-----------------------|--------------------------------|--------|
| Anthropic | 8000 by 8000 px, 10 MB base64; with more than 20 images in a request a stricter per-image limit applies, images of earlier turns counted | Reduces to 2576 px on the long edge and 4784 visual tokens | `ceil(w/28) * ceil(h/28)` |
| OpenAI | 512 MB a request; an image above 30,000 patches is rejected | `detail: "high"` fits within 2048 by 2048 and 2,500 patches; the adapter sends `"original"`, which was seen to keep a 2400 px picture whole (R4, "OpenAI, as run") | `ceil(w/32) * ceil(h/32)` times 1.2 |
| Google | 20 MB for the whole inline request | Tiles of 768 px | 258 a tile |

**Decision**:

- One setting, the largest side of any image given to a model, placeholder 2000 px. It is
  below every provider's reduction threshold for a square image and within Anthropic's
  stricter limit for requests with many images, so what the model sees is what was sent.
- The model is first shown the whole working image, reduced by this service to that size
  with Pillow and drawn with the confirmed grid and numbered edges (below), with a sentence
  stating the map's size in cells. A map up to the
  configured maximum (8192 px) is therefore seen whole at about a quarter scale, and looked
  at closely through `crop_region`, whose output the toolbox already limits to 4096 px and
  which this service reduces further when needed.
- The model works in grid cells throughout. Regions it names are in cells and are converted
  to pixels by this service (a multiplication by the whole-pixel cell size), so no position
  ever depends on the pixels of a reduced picture.
- A trace of 80 steps with up to 4 actions a step can put over 20 images in a request,
  which is why the setting is chosen under Anthropic's stricter limit. Read in step 2
  (T032, 2026-12-12): a request with 21 images of 2000 px is answered, and no stricter
  limit was met at all: 21 images of 2001 px, 21 of 2600 px and 101 of 2600 px were
  answered too, each image counting about 4,760 to 5,100 tokens.

### Reading cell coordinates off a picture

**Decision**: every picture the model is shown lets it read cell coordinates without
counting. The first view is drawn by this service with the confirmed grid and with column
and row numbers along all four edges, in a margin outside the map. A picture returned by
the toolbox comes with a sentence stating the range of cells it covers.

**Tried**: the numbered view drawn with Pillow (its built-in scalable font, so no font
file) over a sample map, for the most columns the configuration allows (`max_columns`, 60).
The whole picture, margins included, stays within the size setting.

| Map, in cells | Size setting | Cell as drawn | Numbers | Result, read from the rendered picture |
|---------------|--------------|---------------|---------|----------------------------------------|
| 60 by 60 | 2000 px (the placeholder) | 32.7 px | 12 px, on every line | Legible |
| 60 by 34 (a wide map) | 2000 px | 32.7 px | 12 px, on every line | Legible |
| 60 by 60 | 1600 px | 26.0 px | 12 px, on every line | Legible; two-digit numbers sit clear of each other |
| 60 by 60 | 1000 px | 16.1 px | 9 px, on every line | Legible but close: neighbouring two-digit numbers nearly touch |
| 60 by 245 (a very tall map) | 1600 px | 6.4 px | 9 px, on every fifth line | Numbers legible; single cells are not: the lines fill the picture. Orientation only (cells under 8 px) |

- **At the maximum columns and the placeholder size, numbered edges stay legible**, with
  every line numbered. The number of columns is bounded at 60, so across the width a cell
  is never drawn under about 32 px at 2000 px.
- The rule that keeps it so, as built: numbers start at 12 px and shrink to the fixed least
  size, 9 px, before the step between numbered lines grows; only when a label no longer fits
  at the least size is every 2nd, then 5th, then 10th line numbered and drawn darker, the
  others lighter. In the first four rows each step is 1 (every line) at 12 px, 12 px, 12 px
  and 9 px; in the last, 9 px at step 5.
- **Orientation only** is defined by size: the view is orientation only when a cell is drawn
  narrower than `VIEW_ORIENTATION_CELL_PX`, 8 px (a fixed value: 6.4 px was not legible, 16 px
  was), or when even step 10 at 9 px does not fit. The picture's sentence then says so.
- Rows are not bounded as columns are. A map much taller than it is wide is drawn with
  small cells, and its first view serves for orientation only (the definition above); the
  model then reads positions from closer views. This is said in the picture's sentence when
  it applies.
- **What "legible" means here**: I rendered the pictures and read them. No provider model
  has been shown one. Whether each model reads the numbers correctly is checked in step 2
  (Anthropic) and step 4, by asking for the cell of a known feature.
- A line is drawn on the *boundary* between cells and numbered from 0, so a number is a
  coordinate, not a cell's name: the point (3, 2) is where the line numbered 3 crosses the
  line numbered 2. This matches the coordinates the model commits.

**The toolbox's pictures**: `crop_region`, `overlay_grid` and `overlay_geometry` each
report `region`, "the part of the map this image shows, in map pixels" (read in
`toolbox/contracts/schemas/*.output.json`). This service divides it by the cell size and
states the range in the result's text. The toolbox is not changed and draws no numbers.

## R9. Events and the stream

**Decision**: as the stand-in does (Feature 2, R6): `fastapi.sse.EventSourceResponse` and
`ServerSentEvent`; the reader going away cancels the generator, which is the signal to stop
the trace.

**Read** in the installed FastAPI 0.167.0: `ServerSentEvent` has a `comment` field for
comment lines, and the module has a `KEEPALIVE_COMMENT` of its own. Whether
`EventSourceResponse` sends keep-alive comments by itself, and at what interval, is to be
checked in step 1; the interval of this service is a setting, so its own comment lines are
sent whatever FastAPI does.

**Settled in step 1 (T024)**, by reading `fastapi/routing.py` of 0.167.0 and by a test. FastAPI
does send keep-alive comments itself, but only for a path operation that yields its events
and is declared with `response_class=EventSourceResponse`: its routing layer then puts the
generator behind a producer task and inserts `: ping` whenever 15 seconds pass without an
item. That interval is the private constant `_PING_INTERVAL`, not a setting, and it runs on
real time, not on the injected clock. This service therefore does not use that route form:
the stream route is declared with a plain response and returns the stream itself
(`api/stream.py`, a `StreamingResponse` with the event-stream media type, built from bytes by
`format_sse_event`). FastAPI then adds nothing, and the only comment lines are the service's
own, after `quiet_stream_seconds` on the injected clock. A test sets FastAPI's interval to
50 ms and sees no comment line in 300 ms of real time. This differs from the stand-in, which
yields `ServerSentEvent` and so has FastAPI's pings as well; the contract allows comment
lines at any time, so both are within it.

The reader going away: Uvicorn 0.56 states ASGI spec 2.3, for which Starlette's streaming
response watches the connection for `http.disconnect` and cancels the stream at once. The
response's own `closed` hook then stops the trace. A test closes a real connection during a
model call and sees the trace end as cancelled inside the 2 seconds. Under a server stating
spec 2.4 or later Starlette would notice only at the next line it sends, which is the next
comment line at the latest.

## R10. Choosing the real backend or the stand-in

**Decision**: the stand-in gets the Compose profile `standin`; the real service has none.

**Tried** with `docker compose up --dry-run` (Compose 5.8.1) on a scratch file of that shape:

| Command | Starts |
|---------|--------|
| `docker compose up` | toolbox, the real backend, frontend |
| `docker compose up toolbox standin frontend` | toolbox, the stand-in, frontend |
| `docker compose up -d --no-deps --force-recreate standin` (what the end-to-end script runs) | the stand-in |

Naming a service on the command line activates its profile, so `frontend/scripts/` works
unchanged. The frontend is the same image either way; its nginx looks `backend` up again
every few seconds (Feature 2). `frontend` no longer waits for the stand-in to be healthy,
since a service outside a profile cannot depend on one inside it.

**The two must not run together**: both hold the alias `backend`. The end-to-end suite is
run from a stopped stack (`docker compose down` first), which the quickstart says.

## R11. Running the stand-in's contract tests against this service

**Read** in `standin/tests/contract/conftest.py`: with `$CONTRACT_BASE_URL` set, the tests
address that backend; a test that asks for a scenario, a duration or a changed setting is
skipped by the tests' own code, because none can be chosen through the contract; the values
compared with are those of `$LIGHTMAPS_CONFIG`.

**Decision**: a test of this service starts the service in process under Uvicorn on a free
port, with the replay adapter and a script of model turns that works on any map, then runs
`uv run --project ../standin pytest tests/contract` with the two variables set, and requires
it to pass. The script is written so that the default trace holds what the unchanged test
`test_the_sample_trace_holds_what_fr_081_asks_for` looks for: three or more phases,
reasoning, a succeeded and a failed tool call, walls, portals and light sources.

**What this leaves**: most tests of cancelling, pacing and a dropped stream choose a
duration and are therefore skipped against any backend but the stand-in. That is how the
suite was written, not a change to it. Those behaviours get tests of this service's own
(plan.md, "Testing"). The numbers of tests run and skipped are reported after step 1, with
any test found to depend on the stand-in (OQ-4).

**The toolbox in these tests**: export and the grid proposal need a real toolbox. The tests
start it as a separate process from `toolbox/`'s own environment on a free port and a
temporary store. `toolbox serve` listens on a fixed port, 8000, which a running stack
already holds, so the tests start its ASGI application with a three-line launcher run by the
toolbox's interpreter. No toolbox code is imported by this service or its tests' process.

**As built in T019**: the fixture `real_toolbox` in `tracer/tests/conftest.py` runs
`uv run --offline --frozen --project toolbox python -c <launcher> <store> <port>` in a process
group of its own, waits for the toolbox's `/health` route, and stops the group at the end of
the test run. It is started once per run, by the first test that asks for it (about 1.5 s).
A toolbox whose environment is missing fails the test with what the toolbox said and the
advice to run `uv sync` there; it is not skipped, so the round trip cannot go unproven.

## R12. The trace record

**Decision**: one JSON Lines file per trace, written once when the trace ends: a header
line, one line per model call, toolbox call and commit in order, and a summary line. The
schema is `contracts/trace-record.schema.json`.

**Rationale**: plain files, readable by a program one line at a time, comparable with
ordinary tools. Each call line carries a start time, a duration and the trace's identifier,
and uses the attribute names of OpenTelemetry's conventions for generative AI
(`gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`) where
one exists, so a line maps to a span without a hand-written table. No OpenTelemetry package
is added and nothing is sent anywhere.

**Alternatives considered**: one JSON document (must be read whole; fine at this size, but
lines are what log shippers take); the OpenTelemetry SDK with a file exporter (a dependency
and a collector format for something that is read by a script).

## R13. Money

**Decision**: `decimal.Decimal` for every price and cost; prices in the configuration as
strings per million tokens. Cost is computed in `Decimal` and kept unrounded while a trace
runs; it is rounded once, to six places, when it becomes the contract's `amount`, which is a
number (a float): the rounded value prints back as the same six places, but a consumer that does
float arithmetic on it may drift.

**Rationale**: a running total in binary floating point drifts, and a call that costs less
than the last reported place must still count toward the budget cap. The cost itself is an
estimate (FR-066, SC-011): it is not compared with a hand calculation or with an invoice.

## R14. Time in tests

**Decision**: a `Clock` with `now`, `sleep` and a deadline wait, passed to everything that
waits: the quiet-stream interval, the call timeouts, the limit on total time. Tests pass a
clock they advance by hand, so the 2-second stop, a 120-second model call and a 10-minute
limit are tested in milliseconds.

## R15. What is not yet proven

Nothing here blocks the plan; each is closed by a named step of the order of work.

| Open point | Closed by |
|------------|-----------|
| The eight model identifiers against the providers themselves (FR-062) | The three Claude identifiers settled at T032, 2026-12-12: all offered (`tracer/MODELS.md`). The other five settled at T042, 2026-12-12: all offered (`tracer/MODELS.md`) |
| The input and output price of each model | The three Claude models confirmed against the pricing page at T032, 2026-12-12; the other five against their pricing pages on 2026-12-12 (`tracer/MODELS.md`). Cached and cache-write prices are not checked further: the cost is an estimate |
| Whether `generate_content` still serves Gemini 4; the plan uses the Interactions API, which the documentation uses throughout | Settled at T041: it does. The adapter uses the Interactions API |
| The exact shape of usage in an Interactions response | Settled at T041 (R4, "Google, as run"), except whether cached tokens are inside the input total: none was reported |
| Google, not seen in any live call: a declined request (nothing is classed as refused) | Stays open. Cached tokens were settled by the real traces of T042: the provider caches by itself and reports them inside the input total |
| OpenAI, not seen in any live call: a declined request, in any of its three shapes | Stays open: the shapes are read from the SDK's types |
| The per-image limit of Anthropic's many-image requests | Settled at T032: none was met. 21 images of 2000 px, the configured size, are answered, and so were 101 images of 2600 px (R8, `tracer/MODELS.md`) |
| Whether each model reads the numbered edges correctly; legibility was judged by reading the rendered pictures, not by a model | Anthropic settled at T032: Haiku 5.5, Sonnet 5.5 and Opus 5.5 each gave the cells of a known feature of a sample map exactly (`tracer/MODELS.md`). OpenAI and Google settled at T042: all five gave them, `gpt-6.1-terra` in one run of two |
| Whether `EventSourceResponse` sends keep-alive comments by itself | Settled at T024: yes, every 15 s of real time, for a route that yields; this service's route returns the response itself, so only its own comment lines are sent (R9) |
| How long a real step takes, how many steps a real map needs, and what it costs | Step 2, reported before anything else is built |
| Which of the stand-in's contract tests run, which are skipped, and whether any depends on the stand-in | Settled at T027: of 404 tests, 197 run and pass, 204 are skipped by the suite itself, and 3 depend on the stand-in's own data (its `success.json` cost, its sample file's bytes, its scenario's grid proposal) and are not applicable; `tracer/tests/contract/test_workspace_contract.py` holds the sorting |
