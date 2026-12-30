# Configuration

Runtime config is environment-based. Secrets belong in `.env.local` for local development or the homelab secret flow for deployment. Do not commit API keys or tokens.

`AppConfig.from_env` is the startup check. It requires Mealie settings and the API key for the selected model provider. Home Assistant and `homelab-functions` settings are not part of that check.

| Variable | Required | Notes |
| --- | --- | --- |
| `LLM_PROVIDER` | no | `xai` (default) or `openai`. |
| `XAI_API_KEY` | for xai | xAI API key. Required when `LLM_PROVIDER` is `xai`, which is the default. |
| `XAI_MODEL` | no | Defaults to `grok-4.7` on the xAI Responses API. |
| `XAI_BASE_URL` | no | Defaults to `https://api.x.ai/v1`. Ignored when the provider is `openai`. |
| `OPENAI_API_KEY` | for openai | OpenAI API key. Required only when `LLM_PROVIDER=openai`. |
| `OPENAI_MODEL` | no | Defaults to `gpt-5.4-mini` when the provider is `openai`. |
| `OPENAI_BASE_URL` | no | OpenAI-compatible base URL, including `/v1`. Used only when the provider is `openai`. Defaults to `https://api.openai.com/v1`. |
| `MEALIE_BASE_URL` | yes | Local Mealie URL reachable from the container, usually `http://host.docker.internal:9925`. |
| `MEALIE_PUBLIC_URL` | no | User-facing Mealie URL used in notifications. |
| `MEALIE_API_TOKEN` | yes | Mealie API token for reading recipes and writing accepted meal plans. |
| `HA_URL` | no | Home Assistant base URL. Not required to start. `homelab-functions` reads it when a Home Assistant connection opens. |
| `HA_LONG_LIVED_TOKEN` | no | Home Assistant token. Not required to start. Required by `homelab-functions` when that connection opens. |
| `HA_ACTION_LISTENER_DISCONNECT_GRACE_SECONDS` | no | Seconds the Home Assistant action listener may stay disconnected before one warning. Defaults to `300`. |
| `HA_WEATHER_ENTITY_ID` | no | Reviewed weather entity. If omitted, the service tries the first `weather.*` entity. |
| `HOMELAB_FUNCTIONS_URL` | no | Notification broker URL. If omitted, `homelab-functions` uses `http://127.0.0.1:8091`. |
| `HOMELAB_FUNCTIONS_TOKEN` | no | Notification broker token. Not required to start. `homelab-functions` requires it when a notification is sent. |
| `HOUSEHOLD_LOCATION` | no | Defaults to `Auburn, NY`. |
| `DATA_DIR` | no | Defaults to `data`. Stores local SQLite plan history. |
| `HOST` / `PORT` | no | Defaults to `0.0.0.0:8080`. |

Plan generation calls the OpenAI-compatible Responses API. The default client is xAI Grok (`grok-4.7` at `https://api.x.ai/v1`) and sends `XAI_API_KEY`. `LLM_PROVIDER=openai` keeps the previous OpenAI client: `OPENAI_API_KEY`, `OPENAI_MODEL`, and `OPENAI_BASE_URL`.

If Home Assistant weather is unavailable, planning still runs with `weather_unavailable=true`; the service does not silently call a public weather API.
