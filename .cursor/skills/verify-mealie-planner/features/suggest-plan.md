# Suggest a plan

Suggest builds a draft from Mealie recipes, asks OpenAI for the meals, notifies Joe, and does not write a dinner to Mealie.

## Sub-features

- `suggest-draft` returns two meals for 2026-06-01 and 2026-06-02.
- `suggest-notify-joe` records one Joe notification titled `Dinner plan ready` with an Accept action for the new plan id.
- `suggest-no-write` leaves the Mealie mealplan list unchanged.
- `suggest-compact` sends recipe ids to OpenAI and omits the full recipe note and instruction text.

## How to get to it (user POV)

- `POST /v1/plans/suggest` with `start_date` `2026-06-01`, `day_count` 3, `dinner_count` 2, and `guidance` `tofu`.

## Driving it with verify.py

Preconditions:

- Doctor passed.
- The Mealie fake still has its two seeded recipes.
- No mealplan exists yet, or you record the current mealplan ids before the call.

- **Suggest.** Send the body above. The helper does this in `check suggest`. Status is 200. Meal titles are `Tofu Tikka Masala` then `Soba Noodle Salad`.
- **Confirm no write.** Read the Mealie fake's mealplan ids. The count is unchanged.
- **Confirm Joe.** Read the notify fake. A new `POST /v1/notify/joe` body has title `Dinner plan ready`, an Accept button, and an action that contains this `plan_id`.
- **Confirm the model payload.** Read the latest OpenAI request. `weather_unavailable` is true, `recipe-tofu` is present, and `FULL_RECIPE_NOTE_NOT_FOR_OPENAI` and `STEP_BY_STEP_NOT_FOR_OPENAI` are absent.
- **Proof.** Keep `check suggest PASS` in the evidence file.

## Gotchas

- Home Assistant is unset on purpose. A plan that required a forecast is a failed run, not a skipped one.
- Suggest must not be treated as success just because the JSON returned. The Mealie fake must still show zero new mealplans.
- The OpenAI fake echoes dates and recipe ids from the request. A title that was not in the Mealie list fails the check.
