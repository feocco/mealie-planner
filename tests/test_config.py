from pathlib import Path

import pytest
from mealie_planner.config import AppConfig, startup_required_env
from mealie_planner.selection.openai_selector import OpenAISelector

_ENV_NAMES = (
    "LLM_PROVIDER",
    "XAI_API_KEY",
    "XAI_MODEL",
    "XAI_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "MEALIE_BASE_URL",
    "MEALIE_API_TOKEN",
    "HA_URL",
    "HA_LONG_LIVED_TOKEN",
    "HA_WEATHER_ENTITY_ID",
    "HOMELAB_FUNCTIONS_URL",
    "HOMELAB_FUNCTIONS_TOKEN",
)


def _load(monkeypatch: pytest.MonkeyPatch, **env: str) -> AppConfig:
    monkeypatch.setattr("mealie_planner.config.load_dotenv", lambda *args, **kwargs: False)
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MEALIE_BASE_URL", "http://mealie.test")
    monkeypatch.setenv("MEALIE_API_TOKEN", "mealie-token")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return AppConfig.from_env()


def _configuration_rows() -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in Path("docs/configuration.md").read_text().splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0].strip("`")] = cells[1]
    return rows


def test_default_provider_is_xai_grok(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _load(monkeypatch, XAI_API_KEY="test-xai-key", OPENAI_BASE_URL="http://127.0.0.1:9/v1")

    assert config.llm_provider == "xai"
    assert config.llm_api_key == "test-xai-key"
    assert config.llm_model == "grok-4.7"
    assert config.llm_base_url == "https://api.x.ai/v1"
    selector = OpenAISelector(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )
    assert str(selector.client.base_url).rstrip("/") == "https://api.x.ai/v1"
    assert selector.client.api_key == "test-xai-key"


def test_openai_provider_keeps_openai_key_model_and_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _load(
        monkeypatch,
        LLM_PROVIDER="OpenAI",
        OPENAI_API_KEY="test-openai-key",
        OPENAI_MODEL="verify-model",
        OPENAI_BASE_URL="http://127.0.0.1:9/v1",
        XAI_BASE_URL="https://api.x.ai/v1",
    )

    assert config.llm_provider == "openai"
    assert config.llm_api_key == "test-openai-key"
    assert config.llm_model == "verify-model"
    assert config.llm_base_url == "http://127.0.0.1:9/v1"
    selector = OpenAISelector(
        api_key=config.llm_api_key,
        model=config.llm_model,
        base_url=config.llm_base_url,
    )
    assert str(selector.client.base_url).rstrip("/") == "http://127.0.0.1:9/v1"


def test_openai_provider_defaults_when_model_and_base_url_are_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _load(monkeypatch, LLM_PROVIDER="openai", OPENAI_API_KEY="test-openai-key")

    assert config.llm_model == "gpt-5.4-mini"
    assert config.llm_base_url == "https://api.openai.com/v1"


def test_startup_requires_the_selected_provider_key(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="XAI_API_KEY is required"):
        _load(monkeypatch)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY is required"):
        _load(monkeypatch, LLM_PROVIDER="openai")
    with pytest.raises(RuntimeError, match="LLM_PROVIDER must be one of"):
        _load(monkeypatch, LLM_PROVIDER="gemini", XAI_API_KEY="test-xai-key")


def test_home_assistant_and_notifier_settings_are_not_startup_requirements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _load(monkeypatch, XAI_API_KEY="test-xai-key")

    assert config.ha_weather_entity_id is None
    assert config.mealie_api_token == "mealie-token"


def test_configuration_doc_matches_startup_requirements() -> None:
    rows = _configuration_rows()
    assert rows["XAI_API_KEY"] == "for xai"
    assert rows["OPENAI_API_KEY"] == "for openai"
    for name in (
        "LLM_PROVIDER",
        "XAI_MODEL",
        "XAI_BASE_URL",
        "OPENAI_MODEL",
        "OPENAI_BASE_URL",
        "HA_URL",
        "HA_LONG_LIVED_TOKEN",
        "HA_WEATHER_ENTITY_ID",
        "HOMELAB_FUNCTIONS_URL",
        "HOMELAB_FUNCTIONS_TOKEN",
    ):
        assert rows[name] == "no", name

    for provider, marker in (("xai", "for xai"), ("openai", "for openai")):
        documented = {name for name, required in rows.items() if required in {"yes", marker}}
        assert documented == set(startup_required_env(provider))

    for path in Path("docs").glob("*.md"):
        text = path.read_text()
        for name in (
            "HA_URL",
            "HA_LONG_LIVED_TOKEN",
            "HOMELAB_FUNCTIONS_URL",
            "HOMELAB_FUNCTIONS_TOKEN",
        ):
            assert f"| `{name}` | yes |" not in text

    configuration = Path("docs/configuration.md").read_text()
    assert "grok-4.7" in configuration
    assert "https://api.x.ai/v1" in configuration
