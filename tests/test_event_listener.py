from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Self

import pytest
from homelab.home_assistant import HomeAssistantError
from mealie_planner.event_listener import (
    DEFAULT_DISCONNECT_GRACE_SECONDS,
    classify_listener_error,
    disconnect_grace_seconds_from_env,
    run_action_listener,
)

LISTENER_LOGGER = "mealie_planner.event_listener"


class ScriptedClient:
    def __init__(self, behavior: str) -> None:
        self.behavior = behavior

    async def __aenter__(self) -> Self:
        if self.behavior == "refuse":
            raise ConnectionRefusedError(
                "Cannot connect to host homeassistant:8123 ssl:default [Connect call failed]"
            )
        if self.behavior == "timeout":
            raise TimeoutError("connect timed out talking to homeassistant")
        if self.behavior == "reset":
            raise ConnectionResetError("connection reset by peer")
        if self.behavior == "auth":
            raise HomeAssistantError("Home Assistant auth failed: invalid_auth")
        if self.behavior == "config":
            raise HomeAssistantError("Missing required environment variables: HA_URL")
        if self.behavior == "unexpected":
            raise RuntimeError("listener exploded")
        if self.behavior == "hang":
            await asyncio.Event().wait()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False

    def add_event_handler(self, handler: object) -> None:
        return None

    async def subscribe_events(self, event_type: str | None = None) -> None:
        return None

    async def wait_closed(self) -> None:
        if self.behavior == "listen-then-close":
            return
        await asyncio.Event().wait()


class ScriptedFactory:
    def __init__(self, behaviors: list[str]) -> None:
        self.behaviors = behaviors
        self.calls = 0

    def __call__(self) -> ScriptedClient:
        index = min(self.calls, len(self.behaviors) - 1)
        self.calls += 1
        return ScriptedClient(self.behaviors[index])


async def _run_listener_until(
    monkeypatch: pytest.MonkeyPatch,
    factory: ScriptedFactory,
    predicate: Callable[[], bool],
    **kwargs: float,
) -> None:
    monkeypatch.setattr(
        "mealie_planner.event_listener.HomeAssistantWebSocketClient.from_env",
        factory,
    )
    task = asyncio.create_task(
        run_action_listener(
            object(),
            reconnect_seconds=kwargs.get("reconnect_seconds", 0.01),
            disconnect_grace_seconds=kwargs.get("disconnect_grace_seconds", 0.2),
            connect_timeout_seconds=kwargs.get("connect_timeout_seconds", 0.05),
        )
    )
    try:
        for _ in range(200):
            if predicate():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("listener did not reach the expected state")
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def _records(caplog: pytest.LogCaptureFixture, level: int) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == LISTENER_LOGGER and record.levelno == level
    ]


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LISTENER_LOGGER]


def test_default_disconnect_grace_is_five_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HA_ACTION_LISTENER_DISCONNECT_GRACE_SECONDS", raising=False)
    assert DEFAULT_DISCONNECT_GRACE_SECONDS == 300
    assert disconnect_grace_seconds_from_env() == 300


def test_disconnect_grace_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HA_ACTION_LISTENER_DISCONNECT_GRACE_SECONDS", "120")
    assert disconnect_grace_seconds_from_env() == 120


def test_classify_listener_error_uses_stable_reasons() -> None:
    refused = ConnectionRefusedError(
        "Cannot connect to host homeassistant:8123 ssl:default [Connect call failed]"
    )
    assert classify_listener_error(refused) == ("transient", "connection refused")
    assert classify_listener_error(TimeoutError("slow")) == (
        "transient",
        "connection timed out",
    )
    assert classify_listener_error(ConnectionResetError("reset")) == (
        "transient",
        "connection reset",
    )
    assert classify_listener_error(HomeAssistantError("Home Assistant auth failed: nope")) == (
        "auth",
        "authentication failed",
    )
    assert classify_listener_error(RuntimeError("boom")) == (
        "unexpected",
        "unexpected error (RuntimeError)",
    )


@pytest.mark.asyncio
async def test_brief_disconnect_recovers_without_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(["refuse", "refuse", "listen"])

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: any(
            "Listening for Mealie planner notification actions" in message
            for message in _messages(caplog)
        ),
        disconnect_grace_seconds=1.0,
    )

    messages = _messages(caplog)
    assert "Mealie planner action listener disconnected: connection refused" in messages
    assert "Mealie planner action listener still disconnected: connection refused" in messages
    assert "Listening for Mealie planner notification actions" in messages
    assert _records(caplog, logging.WARNING) == []
    assert _records(caplog, logging.ERROR) == []
    joined = "\n".join(messages)
    assert "Cannot connect to host" not in joined
    assert "Connect call failed" not in joined


@pytest.mark.asyncio
async def test_sustained_outage_logs_exactly_one_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(["refuse"])

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: len(_records(caplog, logging.WARNING)) >= 1 and factory.calls >= 4,
        disconnect_grace_seconds=0.05,
        reconnect_seconds=0.02,
    )
    await asyncio.sleep(0.08)

    warnings = _records(caplog, logging.WARNING)
    assert len(warnings) == 1
    warning = warnings[0].getMessage()
    assert "Home Assistant has remained unreachable" in warning
    assert "seconds" in warning
    assert "connection refused" in warning
    infos = [record.getMessage() for record in _records(caplog, logging.INFO)]
    assert infos.count("Mealie planner action listener disconnected: connection refused") == 1
    debugs = [record.getMessage() for record in _records(caplog, logging.DEBUG)]
    assert debugs
    assert all("still disconnected: connection refused" in message for message in debugs)


@pytest.mark.asyncio
async def test_hanging_retry_still_logs_sustained_outage_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(["refuse", "hang"])

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: len(_records(caplog, logging.WARNING)) >= 1,
        disconnect_grace_seconds=0.05,
        reconnect_seconds=0.01,
        connect_timeout_seconds=0.2,
    )

    warnings = _records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "Home Assistant has remained unreachable" in warnings[0].getMessage()


@pytest.mark.asyncio
async def test_episode_resets_after_recovery(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(
        ["refuse", "listen-then-close", "listen-then-close", "refuse", "listen"]
    )

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: _messages(caplog).count("Listening for Mealie planner notification actions") >= 3,
        disconnect_grace_seconds=1.0,
    )

    infos = [record.getMessage() for record in _records(caplog, logging.INFO)]
    messages = _messages(caplog)
    assert infos.count("Mealie planner action listener disconnected: connection refused") == 1
    assert infos.count("Mealie planner action listener disconnected: connection closed") == 2
    assert messages.count("Listening for Mealie planner notification actions") == 3
    assert "Mealie planner action listener still disconnected: connection refused" in messages
    assert _records(caplog, logging.WARNING) == []


@pytest.mark.asyncio
async def test_authentication_failure_is_reported_immediately(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(["auth", "listen"])

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: len(_records(caplog, logging.WARNING)) >= 1,
        disconnect_grace_seconds=5.0,
    )

    warnings = _records(caplog, logging.WARNING)
    assert warnings[0].getMessage() == (
        "Mealie planner action listener failed: authentication failed"
    )
    assert "invalid_auth" not in "\n".join(_messages(caplog))
    assert not any("disconnected:" in message for message in _messages(caplog))


@pytest.mark.asyncio
async def test_unexpected_error_is_reported_immediately(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger=LISTENER_LOGGER)
    factory = ScriptedFactory(["unexpected", "listen"])

    await _run_listener_until(
        monkeypatch,
        factory,
        lambda: len(_records(caplog, logging.ERROR)) >= 1,
        disconnect_grace_seconds=5.0,
    )

    errors = _records(caplog, logging.ERROR)
    assert errors[0].getMessage() == (
        "Mealie planner action listener failed: unexpected error (RuntimeError)"
    )
    assert "listener exploded" not in "\n".join(_messages(caplog))
    assert _records(caplog, logging.WARNING) == []
