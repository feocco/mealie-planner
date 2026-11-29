# Mealie Planner verification map

This directory is the maintained source for verifying the user-facing behavior of Mealie Planner. Read the index before driving the app, then use the matching feature file as the recipe.

## Baseline preconditions

- Launch with `./.venv/bin/python .cursor/skills/verify-mealie-planner/verify.py` from the repo root.
- The helper starts its own planner on `127.0.0.1` and its own Mealie, OpenAI, and notify fakes.
- Home Assistant env vars are unset. Weather is unavailable. Planning still runs.
- The Mealie fake serves `Tofu Tikka Masala` (`recipe-tofu`) and `Soba Noodle Salad` (`recipe-soba`).
- Never drive an instance that was not started by this verification run.

## Driving conventions

- Start every recipe from the baseline state unless its preconditions say otherwise.
- Treat every command as literal. The harness is `verify.py`.
- HTTP paths below are the user-facing routes the helper calls.
- Do not remove proof artifacts during cleanup. Evidence stays under `/tmp/verify-mealie-planner/<run_id>/evidence.txt`.

## Proof and skip reporting

- Capture the user action and the resulting state, not only the final response.
- API proof includes the status code and the JSON fields named in the feature file.
- Mealie proof includes the mealplan ids stored by the fake after accept, and the absence of new ids after suggest or dismiss.
- Notification proof includes the notify path and the title recorded by the fake.
- Record the feature id and the `check <name>` line with every artifact.
- Report an unreachable path with the attempted request and the unmet precondition.
- Do not report a skipped entry point as verified through a different path.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses exactly four H2 sections in this order.

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with verify.py` starts with `Preconditions:` and uses labeled bullets that pair each user action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

## Features

- [Health and docs](./health-and-docs.md) covers `GET /health`, `GET /docs`, and the OpenAPI title.
- [Suggest a plan](./suggest-plan.md) covers a draft, Joe's notification, and no Mealie write.
- [Accept a plan](./accept-plan.md) covers the Mealie dinner write, Jess's notification, and the human-dinner refusal.
- [Plan ingredients](./plan-ingredients.md) covers per-plan and latest accepted ingredients.
- [Dismiss a plan](./dismiss-plan.md) covers dismiss without a Mealie write or a new notification.
