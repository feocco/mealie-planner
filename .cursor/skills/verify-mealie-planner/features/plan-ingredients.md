# Plan ingredients

Plan ingredients returns the accepted plan's foods from Mealie recipe detail, grouped by recipe and in a consolidated list. It does not write mealplans or send notifications.

## Sub-features

- `ingredients-plan` returns consolidated `tofu` for an accepted plan.
- `ingredients-latest` returns that same plan from `GET /v1/plans/latest/ingredients`.

## How to get to it (user POV)

- `GET /v1/plans/{plan_id}/ingredients` after accept.
- `GET /v1/plans/latest/ingredients` when you do not have the plan id.

## Driving it with verify.py

Preconditions:

- `check accept` passed for this `plan_id`.
- The plan status is `joe_accepted`.
- The Mealie fake still serves `recipe-tofu` with food name `tofu`.

- **By plan.** `GET /v1/plans/{plan_id}/ingredients`. The helper does this in `check ingredients`. Status is 200. `consolidated` includes `food_name` `tofu`.
- **Latest.** `GET /v1/plans/latest/ingredients`. Status is 200 and `plan_id` matches the accepted plan.
- **Proof.** Keep `check ingredients PASS`.

## Gotchas

- Before accept, this route returns 409. Do not weaken the check to accept that response.
- The ingredients body can include recipe notes. The compact-prompt rule is about the OpenAI request, not this response.
- Latest follows the newest accepted plan. A later refused draft must not replace it.
