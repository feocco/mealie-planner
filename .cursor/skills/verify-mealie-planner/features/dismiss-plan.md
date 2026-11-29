# Dismiss a plan

Dismiss marks a draft `dismissed`. It does not write or delete Mealie dinners, and it does not send another notification.

## Sub-features

- `dismiss-status` stores `dismissed` and returns `{"status":"dismissed"}`.
- `dismiss-no-write` leaves mealplan ids unchanged.
- `dismiss-no-notify` leaves the Joe and Jess notification counts unchanged.

## How to get to it (user POV)

- `POST /v1/plans/{plan_id}/dismiss` on a draft from suggest.

## Driving it with verify.py

Preconditions:

- Doctor passed.
- Record mealplan ids and notification counts before dismiss. Suggest itself adds one Joe notification. Dismiss must not add another.

- **Suggest a draft to dismiss.** `POST /v1/plans/suggest` with the baseline body. The helper does this inside `check dismiss`.
- **Dismiss.** `POST /v1/plans/{plan_id}/dismiss`. Status is 200 and the body status is `dismissed`.
- **Read it back.** `GET /v1/plans/{plan_id}` returns `dismissed`.
- **Confirm Mealie.** Mealplan ids are the same as before dismiss.
- **Confirm silence.** Joe and Jess notification counts are the same as before dismiss.
- **Proof.** Keep `check dismiss PASS`.

## Gotchas

- Count notifications after suggest and before dismiss. The suggest call's Joe notification is expected.
- Dismiss of an unknown id is not this check. The helper dismisses the draft it just created.
- Do not delete the evidence file while removing the scratch database.
