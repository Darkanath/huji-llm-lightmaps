# Contracts: UI Workspace

This feature has one interface between containers: the screen (frontend container) calls the
backend (in this feature, the stand-in container). Its contract exists once, outside both
services, and is not repeated here.

| Interface | Contract | Version |
|-----------|----------|---------|
| Screen to backend: HTTP/JSON requests and one server-sent event stream per trace | [contracts/workspace/v1/](../../../contracts/workspace/v1/README.md) | 1.0.0 |

Files:

- [README.md](../../../contracts/workspace/v1/README.md): the requests, the refusal kinds, the
  event stream, the rules CR-001 to CR-010, the grid rule, versioning.
- [openapi.json](../../../contracts/workspace/v1/openapi.json): the requests, OpenAPI 3.1.
- [schemas/api.schema.json](../../../contracts/workspace/v1/schemas/api.schema.json): request
  and response bodies.
- [schemas/events.schema.json](../../../contracts/workspace/v1/schemas/events.schema.json):
  the trace events.
- [examples/](../../../contracts/workspace/v1/examples/): recorded, schema-valid event
  sequences.

The contract was checked when it was written (2026-12-10): `openapi.json` is valid OpenAPI
3.1, both schema files are valid JSON Schema 2020-12, every example validates, and both
generators (research.md R5) produce code from the schema files.

The toolbox of Feature 1 is not called in this feature, so its contracts are unchanged.

The stand-in's scenario files and the shared configuration are not contracts between
containers; they are described in [data-model.md](../data-model.md).
