"""Authenticated websocket bridge for Familieopgaver kitchen dashboards.

No API tokens or children's passwords are exposed to client-side JavaScript.
"""

from __future__ import annotations

import asyncio
import logging
import secrets

import aiohttp
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
CHILD = {"complete", "redeem"}
PARENT = {"approve", "reject", "parent-complete", "adjust-coins", "deliver", "refund"}
FIELDS = {
    "complete": ("child_id", "task_id", "child_password"),
    "redeem": ("child_id", "reward_id", "child_password"),
    "approve": ("child_id", "task_id", "day"),
    "reject": ("child_id", "task_id", "day"),
    "parent-complete": ("child_id", "task_id"),
    "adjust-coins": ("child_id", "delta"),
    "deliver": ("redemption_id",),
    "refund": ("redemption_id",),
}


def _may_approve(entry, user):
    """Allow HA admins and explicitly authorized parent users only."""
    if user.is_admin:
        return True
    listed = entry.options.get("parent_user_ids", "")
    return user.id in {part.strip() for part in listed.split(",") if part.strip()}


@websocket_api.websocket_command({
    vol.Required("type"): "familieopgaver/data",
    vol.Optional("entry_id"): str,
})
@websocket_api.async_response
async def websocket_data(hass, connection, msg):
    """Provide safe live data to a connected Home Assistant user."""
    coordinators = hass.data.get(DOMAIN, {})
    entry_id = msg.get("entry_id") or next(iter(coordinators.keys()), None)
    coordinator = coordinators.get(entry_id)
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if coordinator is None or entry is None:
        connection.send_error(msg["id"], "not_found", "Integration not found")
        return
    connection.send_result(msg["id"], {**coordinator.data,
                                         "can_approve": _may_approve(entry, connection.user)})


@websocket_api.websocket_command({
    vol.Required("type"): "familieopgaver/action",
    vol.Optional("entry_id"): str,
    vol.Required("action"): vol.In(CHILD | PARENT),
    vol.Optional("child_id"): int,
    vol.Optional("task_id"): int,
    vol.Optional("reward_id"): int,
    vol.Optional("redemption_id"): int,
    vol.Optional("delta"): int,
    vol.Optional("day"): str,
    vol.Optional("child_password"): str,
    vol.Optional("request_id"): str,
})
@websocket_api.async_response
async def websocket_action(hass, connection, msg):
    """Proxy an authenticated, role-restricted mutation to the app server."""
    coordinators = hass.data.get(DOMAIN, {})
    entry_id = msg.get("entry_id") or next(iter(coordinators.keys()), None)
    coordinator = coordinators.get(entry_id)
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if coordinator is None or entry is None:
        connection.send_error(msg["id"], "not_found", "Integration not found")
        return

    action = msg["action"]
    is_parent_action = action in PARENT
    if is_parent_action and not _may_approve(entry, connection.user):
        connection.send_error(msg["id"], "forbidden", "Administrator role required")
        return

    key_name = "parent_action_token" if is_parent_action else "child_action_token"
    token = entry.options.get(key_name)
    if not token:
        connection.send_error(msg["id"], "not_configured", "Action token is not configured")
        return

    payload = {field: msg[field] for field in FIELDS[action] if field in msg}
    if set(payload) != set(FIELDS[action]):
        connection.send_error(msg["id"], "invalid_input", "Missing fields")
        return
    if action == "redeem":
        # One unique id per deliberate purchase, reused only during a retry.
        payload["request_id"] = msg.get("request_id") or secrets.token_hex(16)

    # The child password travels only to the backend and is never logged or saved.
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(15):
            async with session.post(
                f"{coordinator.url}/api/v1/actions/{action}",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            ) as response:
                result = await response.json(content_type=None)
                if response.status != 200 or not result.get("ok"):
                    # Don't echo external validation details or passwords.
                    connection.send_error(msg["id"], "action_failed", str(result.get("error", "Request failed")))
                    return
    except (aiohttp.ClientError, TimeoutError, ValueError, TypeError):
        _LOGGER.warning("Unable to execute Familieopgaver action %s", action)
        connection.send_error(msg["id"], "connection_error", "Familieopgaver API unavailable")
        return

    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], {"ok": True, "action": action})


def register_websocket_commands(hass):
    """Register once during integration setup."""
    websocket_api.async_register_command(hass, websocket_data)
    websocket_api.async_register_command(hass, websocket_action)
