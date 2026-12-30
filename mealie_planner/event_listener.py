from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from homelab import HomeAssistantWebSocketClient
from homelab.home_assistant import HomeAssistantError

from mealie_planner.actions import ActionHandler

LOGGER = logging.getLogger(__name__)

DEFAULT_RECONNECT_SECONDS = 10.0
DEFAULT_DISCONNECT_GRACE_SECONDS = 300.0
DEFAULT_CONNECT_TIMEOUT_SECONDS = 30.0
DISCONNECT_GRACE_ENV = "HA_ACTION_LISTENER_DISCONNECT_GRACE_SECONDS"

_TRANSIENT_HOME_ASSISTANT_MARKERS = (
    "websocket is not connected",
    "websocket failed",
    "websocket reader is not running",
    "websocket reader started without a connection",
)


@dataclass
class _DisconnectEpisode:
    started_at: float
    reason: str
    warned: bool = False
    watchdog: asyncio.Task[None] | None = field(default=None, repr=False)


def disconnect_grace_seconds_from_env(
    default: float = DEFAULT_DISCONNECT_GRACE_SECONDS,
) -> float:
    raw = os.environ.get(DISCONNECT_GRACE_ENV)
    if raw is None or not raw.strip():
        return default
    return float(raw)


def classify_listener_error(exc: BaseException) -> tuple[str, str]:
    """Return (kind, stable reason) without copying exception text into logs."""

    if isinstance(exc, TimeoutError):
        return "transient", "connection timed out"
    if isinstance(exc, ConnectionRefusedError):
        return "transient", "connection refused"
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
        return "transient", "connection reset"
    if isinstance(exc, aiohttp.ServerDisconnectedError):
        return "transient", "connection closed"
    if isinstance(exc, aiohttp.ClientConnectorError):
        os_error = getattr(exc, "os_error", None)
        if isinstance(os_error, ConnectionRefusedError):
            return "transient", "connection refused"
        if isinstance(os_error, TimeoutError):
            return "transient", "connection timed out"
        if isinstance(os_error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return "transient", "connection reset"
        return "transient", "connection failed"
    if isinstance(exc, aiohttp.ClientConnectionError):
        return "transient", "connection failed"
    if isinstance(exc, HomeAssistantError):
        detail = str(exc).lower()
        if "auth" in detail:
            return "auth", "authentication failed"
        if "missing required" in detail or "ha_url must" in detail:
            return "config", "configuration error"
        if any(marker in detail for marker in _TRANSIENT_HOME_ASSISTANT_MARKERS):
            return "transient", "connection closed"
        return "unexpected", f"unexpected error ({type(exc).__name__})"
    if isinstance(exc, OSError):
        return "transient", "connection failed"
    return "unexpected", f"unexpected error ({type(exc).__name__})"


def _format_seconds(value: float) -> str:
    rounded = round(value)
    if abs(value - rounded) < 0.05:
        return str(int(rounded))
    return f"{value:.1f}"


async def _cancel_watchdog(episode: _DisconnectEpisode | None) -> None:
    if episode is None or episode.watchdog is None:
        return
    episode.watchdog.cancel()
    with suppress(asyncio.CancelledError):
        await episode.watchdog
    episode.watchdog = None


async def run_action_listener(
    planner: Any,
    *,
    reconnect_seconds: float = DEFAULT_RECONNECT_SECONDS,
    disconnect_grace_seconds: float | None = None,
    connect_timeout_seconds: float = DEFAULT_CONNECT_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    handler = ActionHandler(planner)
    grace_seconds = (
        disconnect_grace_seconds
        if disconnect_grace_seconds is not None
        else disconnect_grace_seconds_from_env()
    )
    episode: _DisconnectEpisode | None = None

    async def warn_if_unreachable(active: _DisconnectEpisode) -> None:
        remaining = grace_seconds - (clock() - active.started_at)
        if remaining > 0:
            await asyncio.sleep(remaining)
        if active.warned:
            return
        elapsed = max(grace_seconds, clock() - active.started_at)
        LOGGER.warning(
            "Mealie planner action listener: Home Assistant has remained unreachable "
            "for %s seconds (%s)",
            _format_seconds(elapsed),
            active.reason,
        )
        active.warned = True

    def start_episode(reason: str) -> _DisconnectEpisode:
        active = _DisconnectEpisode(started_at=clock(), reason=reason)
        LOGGER.info("Mealie planner action listener disconnected: %s", reason)
        active.watchdog = asyncio.create_task(
            warn_if_unreachable(active),
            name="mealie-planner-ha-disconnect-grace",
        )
        return active

    def note_transient(reason: str) -> None:
        nonlocal episode
        if episode is None:
            episode = start_episode(reason)
            return
        episode.reason = reason
        LOGGER.debug("Mealie planner action listener still disconnected: %s", reason)
        if not episode.warned and (clock() - episode.started_at) >= grace_seconds:
            elapsed = clock() - episode.started_at
            LOGGER.warning(
                "Mealie planner action listener: Home Assistant has remained unreachable "
                "for %s seconds (%s)",
                _format_seconds(elapsed),
                episode.reason,
            )
            episode.warned = True

    async def reset_episode() -> None:
        nonlocal episode
        await _cancel_watchdog(episode)
        episode = None

    try:
        while True:
            client: Any | None = None
            entered = False
            try:
                connected_client = HomeAssistantWebSocketClient.from_env()
                client = connected_client
                ha = await asyncio.wait_for(
                    connected_client.__aenter__(),
                    timeout=connect_timeout_seconds,
                )
                entered = True
                ha.add_event_handler(handler.handle_event)
                await asyncio.wait_for(
                    ha.subscribe_events("mobile_app_notification_action"),
                    timeout=connect_timeout_seconds,
                )
                await reset_episode()
                LOGGER.info("Listening for Mealie planner notification actions")
                await ha.wait_closed()
                note_transient("connection closed")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                kind, reason = classify_listener_error(exc)
                if kind == "transient":
                    note_transient(reason)
                    await asyncio.sleep(reconnect_seconds)
                    continue
                if kind in {"auth", "config"}:
                    LOGGER.warning("Mealie planner action listener failed: %s", reason)
                else:
                    LOGGER.error("Mealie planner action listener failed: %s", reason)
                await reset_episode()
                await asyncio.sleep(reconnect_seconds)
            else:
                await asyncio.sleep(reconnect_seconds)
            finally:
                if client is not None:
                    with suppress(Exception):
                        await client.__aexit__(None, None, None)
                    if not entered:
                        close = getattr(client, "close", None)
                        if close is not None:
                            with suppress(Exception):
                                result = close()
                                if asyncio.iscoroutine(result):
                                    await result
    finally:
        await _cancel_watchdog(episode)
