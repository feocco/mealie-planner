from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_LLM_PROVIDER = "xai"
XAI_DEFAULT_MODEL = "grok-4.7"
XAI_DEFAULT_BASE_URL = "https://api.x.ai/v1"
OPENAI_DEFAULT_MODEL = "gpt-5.4-mini"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"

# api key env, model env, default model, base URL env, default base URL
_PROVIDERS: dict[str, tuple[str, str, str, str, str]] = {
    "xai": (
        "XAI_API_KEY",
        "XAI_MODEL",
        XAI_DEFAULT_MODEL,
        "XAI_BASE_URL",
        XAI_DEFAULT_BASE_URL,
    ),
    "openai": (
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        OPENAI_DEFAULT_MODEL,
        "OPENAI_BASE_URL",
        OPENAI_DEFAULT_BASE_URL,
    ),
}

ALWAYS_REQUIRED = ("MEALIE_BASE_URL", "MEALIE_API_TOKEN")


def startup_required_env(provider: str) -> tuple[str, ...]:
    """Env vars `AppConfig.from_env` refuses to start without for this provider."""
    return (provider_spec(provider)[0], *ALWAYS_REQUIRED)


def provider_spec(provider: str) -> tuple[str, str, str, str, str]:
    try:
        return _PROVIDERS[provider]
    except KeyError:
        known = ", ".join(sorted(_PROVIDERS))
        raise RuntimeError(f"LLM_PROVIDER must be one of: {known}") from None


@dataclass(frozen=True)
class AppConfig:
    llm_provider: str
    llm_api_key: str
    llm_model: str
    llm_base_url: str
    mealie_base_url: str
    mealie_api_token: str
    mealie_public_url: str
    data_dir: Path
    household_location: str
    ha_weather_entity_id: str | None

    @classmethod
    def from_env(cls) -> AppConfig:
        load_dotenv(".env.local")
        load_dotenv()
        provider = os.environ.get("LLM_PROVIDER", DEFAULT_LLM_PROVIDER).strip().lower()
        provider = provider or DEFAULT_LLM_PROVIDER
        api_key_env, model_env, default_model, base_url_env, default_base_url = provider_spec(
            provider
        )
        return cls(
            llm_provider=provider,
            llm_api_key=required(api_key_env),
            llm_model=_setting(model_env, default_model),
            llm_base_url=_setting(base_url_env, default_base_url),
            mealie_base_url=required("MEALIE_BASE_URL"),
            mealie_api_token=required("MEALIE_API_TOKEN"),
            mealie_public_url=os.environ.get("MEALIE_PUBLIC_URL", "https://mealie.feocco.com"),
            data_dir=Path(os.environ.get("DATA_DIR", "data")),
            household_location=os.environ.get("HOUSEHOLD_LOCATION", "Auburn, NY"),
            ha_weather_entity_id=os.environ.get("HA_WEATHER_ENTITY_ID") or None,
        )


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _setting(name: str, default: str) -> str:
    value = os.environ.get(name, default).strip()
    return value or default
