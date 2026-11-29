import asyncio
from datetime import date

import pytest
from mealie_planner.actions import ActionHandler
from mealie_planner.event_listener import run_action_listener
from mealie_planner.weather import HomeAssistantWeatherProvider


class FakePlanner:
    def __init__(self):
        self.accepted = []
        self.regenerated = []
        self.dismissed = []

    async def accept(self, plan_id, *, reviewer="joe"):
        self.accepted.append((plan_id, reviewer))

    async def regenerate(self, plan_id, feedback=None, *, reviewer="joe"):
        self.regenerated.append((plan_id, feedback, reviewer))

    async def dismiss(self, plan_id):
        self.dismissed.append(plan_id)


@pytest.mark.asyncio
async def test_action_handler_routes_stage_aware_accept_regenerate_dismiss_and_reply() -> None:
    planner = FakePlanner()
    handler = ActionHandler(planner)

    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_ACCEPT_JOE::p1"},
        }
    )
    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_REGENERATE_JESS::p2"},
        }
    )
    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_DISMISS::p3"},
        }
    )
    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_REPLY_JESS::p4", "reply_text": "less pasta"},
        }
    )

    assert planner.accepted == [("p1", "joe")]
    assert planner.regenerated == [("p2", None, "jess"), ("p4", "less pasta", "jess")]
    assert planner.dismissed == ["p3"]


@pytest.mark.asyncio
async def test_action_handler_routes_pre_handoff_actions_to_joe() -> None:
    planner = FakePlanner()
    handler = ActionHandler(planner)

    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_ACCEPT::legacy"},
        }
    )
    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_REGENERATE::legacy"},
        }
    )
    await handler.handle_event(
        {
            "event_type": "mobile_app_notification_action",
            "data": {"action": "MEALIE_PLANNER_REPLY::legacy", "reply_text": "more tofu"},
        }
    )

    assert planner.accepted == [("legacy", "joe")]
    assert planner.regenerated == [("legacy", None, "joe"), ("legacy", "more tofu", "joe")]


class BrokenHA:
    async def __aenter__(self):
        raise RuntimeError("HA is down")

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_weather_provider_returns_explicit_unavailable_context() -> None:
    provider = HomeAssistantWeatherProvider(ha_factory=lambda: BrokenHA(), location="Auburn, NY")

    weather = await provider.get_weather(date(2026, 5, 25), 4)

    assert weather.weather_unavailable is True
    assert weather.location == "Auburn, NY"
    assert weather.daily == []


class FlakyHA:
    def __init__(self, calls: list[int]) -> None:
        self.calls = calls

    async def __aenter__(self):
        self.calls.append(1)
        if len(self.calls) == 1:
            raise RuntimeError("HA is down")
        raise asyncio.CancelledError

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False


@pytest.mark.asyncio
async def test_action_listener_retries_after_home_assistant_outage(monkeypatch) -> None:
    calls: list[int] = []

    async def sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(
        "mealie_planner.event_listener.HomeAssistantWebSocketClient.from_env",
        lambda: FlakyHA(calls),
    )
    monkeypatch.setattr("mealie_planner.event_listener.asyncio.sleep", sleep)

    with pytest.raises(asyncio.CancelledError):
        await run_action_listener(object())

    assert len(calls) == 2
