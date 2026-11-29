# Accept a plan

Accept writes the draft dinners to Mealie, marks the plan `joe_accepted`, and notifies Jess. Accept refuses when a dinner already exists on one of those dates and leaves that row in place.

## Sub-features

- `accept-write` stores two new Mealie mealplans whose ids match `created_entry_ids`.
- `accept-status` stores `joe_accepted` on `GET /v1/plans/{plan_id}`.
- `accept-notify-jess` records `Dinner plan from Joe`.
- `accept-refuse-human` returns an error and keeps `human-dinner-1`.

## How to get to it (user POV)

- `POST /v1/plans/{plan_id}/accept` after suggest.
- The same route after a dinner already exists on a plan date.

## Driving it with verify.py

Preconditions:

- `check suggest` and `check get-plan` passed for this `plan_id`.
- The plan status is `draft_for_joe`.
- For the refusal, a mealplan with id `human-dinner-1`, `entryType` `dinner`, and the first meal's date is already in the Mealie fake.

- **Accept.** `POST /v1/plans/{plan_id}/accept`. The helper does this in `check accept`. Status is 200. `created_entry_ids` has two ids. Both ids are new rows in the Mealie fake.
- **Read it back.** `GET /v1/plans/{plan_id}` returns `joe_accepted`.
- **Confirm Jess.** The notify fake has a new `POST /v1/notify/jess` titled `Dinner plan from Joe`.
- **Refuse.** Suggest another plan, insert `human-dinner-1` on its first meal date, then accept. The helper does this in `check refuse-human-dinner`. Status is 400 or higher. `human-dinner-1` is still stored. The plan stays `draft_for_joe`.
- **Proof.** Keep `check accept PASS` and `check refuse-human-dinner PASS`.

## Gotchas

- Accept of a second plan on the same dates also fails, because the first plan's dinners are not owned by the new plan. That is the same refusal as a human dinner.
- The refusal is an HTTP error from the real process. Do not catch it inside the planner and call the check passed.
- Joe's accept is the first write. Do not call the ingredients route before it if you expect 200.
