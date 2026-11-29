# Health and docs

Health and docs tell a caller that this process is Mealie Planner and which plan routes it exposes.

## Sub-features

- `health-ok` returns `status=ok` from `GET /health`.
- `docs-title` returns HTML from `GET /docs` that names Mealie Planner.
- `openapi-suggest` lists `POST /v1/plans/suggest` in `GET /openapi.json`.

## How to get to it (user POV)

- Open `GET /health`.
- Open `GET /docs`.
- Open `GET /openapi.json`.

## Driving it with verify.py

Preconditions:

- The helper printed `doctor health status=ok` and `service=mealie-planner`.
- The doctor URL is `127.0.0.1`.

- **Health.** Open `GET /health`. The helper does this in `check health`. Status is 200 and the body is `{"status":"ok"}`.
- **Docs.** Open `GET /docs`. The helper does this in `check docs`. Status is 200 and the HTML contains `Mealie Planner`.
- **OpenAPI.** Open `GET /openapi.json`. The same check requires `paths` to include `/v1/plans/suggest`.
- **Proof.** Keep the `doctor` line and the `check health PASS` and `check docs PASS` lines in the evidence file.

## Gotchas

- `GET /docs` is the Swagger shell. Route paths are on `GET /openapi.json`, not in the HTML.
- A TCP accept on the port is not health. Wait for `status=ok` and the OpenAPI title.
