---
name: verify-mealie-planner
description: >-
  Prove mealie-planner by running the real uvicorn process against a fake
  Mealie, a fake OpenAI Responses API, and a fake homelab-functions notify
  edge. Use when checking GET /health, GET /docs, POST /v1/plans/suggest,
  accept, ingredients, or dismiss from this checkout without real secrets,
  Home Assistant, or a deploy.
---

# Verify mealie-planner

This skill drives the real `mealie-planner` process in this checkout. It does
not deploy, does not read `.env`, and does not use production tokens.

## Launch

From the repo root, with `.venv` already installed (`pip install -e .`):

```bash
./.venv/bin/python .cursor/skills/verify-mealie-planner/verify.py
```

That one command is the launch. The helper binds three `127.0.0.1` fakes:

- Mealie at `GET /api/recipes`, `GET /api/recipes/{id}`, `GET/POST /api/households/mealplans`, and `DELETE /api/households/mealplans/{id}`
- OpenAI Responses at `POST /v1/responses`
- homelab-functions at `POST /v1/notify/joe` and `POST /v1/notify/jess`

It then starts `./.venv/bin/python -m uvicorn mealie_planner.main:app` with a
scratch `DATA_DIR`, generated tokens, and those loopback URLs. Child cwd is
the scratch directory, so `load_dotenv()` does not see a repo `.env`. The
child environment is built from scratch. Proxy variables are not copied.
Home Assistant variables are omitted, so weather stays unavailable and the
action listener retries in the background.

Ready means stdout contains `doctor health status=ok` and
`service=mealie-planner`. A process that answers TCP is not enough. Doctor
also requires `GET /openapi.json` to name `Mealie Planner`.

Each run owns a new scratch directory, new ports, and new tokens. Do not
point this helper at a deployed host. Do not drive a server you did not start.

## Doctor

There is no long-lived verify instance to attach to. If anything looks off,
run the same command again. After launch, the helper probes `GET /health` on
the child it started, then `GET /openapi.json`, and prints a `doctor` line
with the pid and the loopback URL. Refuse to drive when that line is missing,
the pid is dead, or the OpenAPI title is not `Mealie Planner`.

## Drive

The helper then runs the ordered checks in
`.cursor/skills/verify-mealie-planner/verify.py`. Stdout prints
`check <name> PASS` or `check FAIL` for each row.

| Check | Expected observable |
| --- | --- |
| `health` | `GET /health` returns 200 with `status=ok` |
| `docs` | `GET /docs` returns 200 HTML that names `Mealie Planner`, and OpenAPI lists `POST /v1/plans/suggest` |
| `suggest` | `POST /v1/plans/suggest` returns Tofu Tikka Masala and Soba Noodle Salad, writes no mealplan, and the notify fake records Joe's `Dinner plan ready` with an Accept action for that plan |
| `get-plan` | `GET /v1/plans/{plan_id}` returns `draft_for_joe` |
| `accept` | `POST /v1/plans/{plan_id}/accept` returns two new mealplan ids that the Mealie fake stored, the plan becomes `joe_accepted`, and Jess gets `Dinner plan from Joe` |
| `ingredients` | `GET /v1/plans/{plan_id}/ingredients` and `GET /v1/plans/latest/ingredients` include consolidated `tofu` |
| `dismiss` | A second suggest, then dismiss, leaves mealplans and notification counts unchanged and stores `dismissed` |
| `refuse-human-dinner` | Accept returns an error when a dinner already exists on a plan date, and the human mealplan id is still present |
| `edge-auth` | Mealie, OpenAI, and notify each accepted the generated bearer and rejected none |

The suggest check also reads the OpenAI request. It must include `recipe-tofu`
and `weather_unavailable=true`, and it must not include the full recipe note
or instruction text the Mealie fake served.

Feature recipes live in [`features/README.md`](features/README.md). Use the
feature file for the path you are proving. The helper still runs every check
in one process so cleanup stays with the same owner.

Stable handles are the route paths and the `check <name>` lines.

## Evidence

The helper writes a transcript to a new file under
`/tmp/verify-mealie-planner/<run_id>/evidence.txt` and prints that path on
`lifecycle start`. The transcript records launch, doctor, each check, cleanup,
and `result PASS` or `result FAIL`. It does not print bearer values.

Proof standards:

- Exercise the real HTTP routes on the real uvicorn process. Do not call
  `PlannerService` or other in-process fakes.
- Capture the action and the result. For suggest, keep both the draft titles
  and the Joe notification. For accept, keep both the response ids and the
  mealplans stored by the Mealie fake.
- Mocks are only the production boundaries already isolated by this service.
  Mealie, OpenAI, and homelab-functions are loopback HTTP fakes. Home
  Assistant is left unconfigured, which is the production failure path for
  weather. The helper must not contact a non-loopback address.
- After cleanup, the evidence file must still exist at the printed path.

## Cleanup

Cleanup always runs after success or failure. It sends `SIGTERM` then
`SIGKILL` only to the process group the helper started. It does not kill by
process name. It stops the fake servers, deletes the scratch directory, and
leaves the evidence file in place. Stdout must include
`lifecycle cleanup complete scratch_removed=true` and
`lifecycle evidence exists=true`.

If the helper itself is killed with SIGKILL, this process cannot run
cleanup. Read the evidence file for that `run_id`. The `scratch=` field on
`lifecycle launch` is that run's directory, and `pid=` is the child. If the
pid's cwd is still that scratch directory, send SIGTERM to that process
group, then delete only that scratch directory. Do not kill by process name.

## Helpers

`verify.py` is executable. Invoke it with the repo venv from the repo root:

```bash
./.venv/bin/python .cursor/skills/verify-mealie-planner/verify.py
```

It accepts no flags. Launch, doctor, drive, evidence, and cleanup are phases
of that process. They show up as `lifecycle`, `doctor`, `check`, and `result`
lines. Exit status is 0 only when every check passed and evidence still
exists after cleanup.

When the app changes, run `/maintain-verification-skill` so this map stays
honest.
