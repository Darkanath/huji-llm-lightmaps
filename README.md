# VTT Lightmap Tracer

Turns a battlemap image into a [Universal VTT](https://arkenforge.com/universal-vtt-files/)
file with walls, doors and lights, so the map can be imported into a virtual tabletop with
line-of-sight and dynamic lighting already set up.

Hosted multimodal LLMs (OpenAI, Google Gemini, Anthropic Claude) recognise what is a wall or a
door. Plain, tested Python does everything exact: grid math, coordinates, geometry clean-up and
writing the file. No model is trained and no GPU is needed.

## Status

Early design. No runnable code yet.

| Feature              | Spec                                                         | State     |
|----------------------|--------------------------------------------------------------|-----------|
| 001 Agent toolbox    | [specs/001-agent-toolbox/spec.md](specs/001-agent-toolbox/spec.md) | Specified |

## How the project is run

The project follows spec-driven development with [Spec Kit](https://github.com/github/spec-kit).

- [.specify/memory/constitution.md](.specify/memory/constitution.md) holds the project's
  principles. It overrides other guidance.
- `specs/NNN-feature-name/` holds each feature's specification, plan and tasks.
- `.claude/skills/` holds the Spec Kit commands (`/speckit-specify`, `/speckit-plan`, ...).

## Planned shape

- Every component in its own Docker container, started together with one Docker Compose
  command on a CPU-only laptop.
- One React + TypeScript frontend container; Python backend services.
- Multi-agent orchestration with LangGraph; the model for each agent role is chosen in the UI.
- A fixed set of reference maps with ground truth, used to compare models on quality, latency
  and cost.

## API keys

API keys are read from environment variables or entered in the UI for the session. They are
never written to disk or logged. Do not commit `.env` files.
