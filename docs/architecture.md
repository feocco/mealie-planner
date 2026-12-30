# Architecture

Mealie Planner is a small FastAPI service with four boundaries:

1. Mealie API reads recipe metadata and writes accepted dinner plans.
2. Home Assistant provides weather context and mobile notification action events.
3. `homelab-functions` sends Joe and Jess phone notifications.
4. The configured model provider chooses the plan from compact candidate recipe metadata. The default provider is xAI Grok. `LLM_PROVIDER=openai` keeps OpenAI.

```mermaid
flowchart LR
  API["FastAPI service"] --> Store["SQLite draft store"]
  API --> Mealie["Mealie API"]
  API --> Selector["Model selector"]
  Selector --> Model["xAI Grok or OpenAI Responses API"]
  API --> Notify["homelab-functions notify_joe / notify_jess"]
  HA["Home Assistant WebSocket"] --> API
  HA --> Weather["Weather forecast"]
```

The core planning logic is intentionally isolated under `mealie_planner/selection/`:

- `rules.py` handles deterministic date selection and recipe prefiltering.
- `openai_selector.py` owns the prompt, compact payload, Responses API call, and structured-output schema. The client base URL and key come from `LLM_PROVIDER`.
- `schema.py` validates accepted model output against candidate recipe ids and requested dates.

The model request excludes full recipe instructions and full ingredient lists by default. It sends recipe id, slug, title, categories, tags, tools, servings, and a small ingredient-anchor list.

Notification buttons are not handled by `homelab-functions`; the app listens directly to Home Assistant `mobile_app_notification_action` events and routes stage-aware Accept, Regenerate, Dismiss, and typed replies. The listener reconnects on its own after a Home Assistant restart. A brief disconnect is logged at INFO, later retries in that episode at DEBUG, and one WARNING is logged only if Home Assistant stays unreachable past `HA_ACTION_LISTENER_DISCONNECT_GRACE_SECONDS` (default 300).

The approval flow is sequential. Joe receives the first draft. Joe's Accept writes planner-owned dinner entries to Mealie and sends the accepted plan to Jess. Jess can regenerate from typed feedback, and Jess's Accept replaces only the entries tracked for that same planner plan before notifying Joe.
