"""Home Assistant integration for the Familieopgaver REST API."""

from __future__ import annotations

from datetime import timedelta
import base64
from pathlib import Path
import asyncio
import logging

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.components.lovelace.const import LOVELACE_DATA, MODE_STORAGE
from homeassistant.components.lovelace.resources import ResourceStorageCollection
from homeassistant.components.http import StaticPathConfig
from .kitchen import register_websocket_commands
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_API_TOKEN, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]

CARD_BASE_URL = "/familieopgaver/kitchen-card.js"


async def async_register_dashboard_resource(hass: HomeAssistant) -> None:
    """Own one versioned Lovelace resource and migrate manual entries safely.

    This updates the resource in Home Assistant's storage whenever the
    integration version changes. Only Familieopgaver's exact card path is
    considered; unrelated user resources are never modified.
    """
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != MODE_STORAGE:
        _LOGGER.info(
            "Automatic Familieopgaver resource updates require Lovelace storage mode; "
            "YAML-managed Lovelace resources must be updated manually."
        )
        return

    resources = lovelace.resources
    if not isinstance(resources, ResourceStorageCollection):
        return

    # HA lazily loads the resource store. Read it BEFORE querying or changing
    # entries so startup cannot overwrite the user's existing resources.
    await resources.async_get_info()
    integration = await async_get_integration(hass, DOMAIN)
    version = integration.manifest.get("version")
    if not version:
        _LOGGER.warning("Cannot register Familieopgaver card: integration version missing")
        return
    desired_url = f"{CARD_BASE_URL}?v={version}"
    matching = [
        item for item in resources.async_items()
        if item.get("url", "").split("?", 1)[0] == CARD_BASE_URL
    ]

    try:
        if not matching:
            await resources.async_create_item(
                {"url": desired_url, "res_type": "module"}
            )
            _LOGGER.info("Registered Familieopgaver dashboard resource: %s", desired_url)
            return

        # Retain the oldest entry's resource ID and remove extra registrations
        # only if they point to the exact same Familieopgaver card script.
        primary = matching[0]
        if primary.get("url") != desired_url or primary.get("res_type") != "module":
            await resources.async_update_item(
                primary["id"], {"url": desired_url, "res_type": "module"}
            )
            _LOGGER.info("Updated Familieopgaver dashboard resource to %s", desired_url)
        for duplicate in matching[1:]:
            await resources.async_delete_item(duplicate["id"])
    except (ValueError, KeyError, RuntimeError) as err:
        _LOGGER.warning("Unable to register Familieopgaver card resource: %s", err)



async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Expose the kitchen card and register authenticated websocket commands."""
    register_websocket_commands(hass)
    await hass.http.async_register_static_paths([
        StaticPathConfig(
            CARD_BASE_URL,
            str(Path(__file__).with_name("kitchen-card.js")),
            False,
        )
    ])
    try:
        await async_register_dashboard_resource(hass)
    except Exception:
        # A dashboard resource issue must not prevent the core API integration
        # and its family sensors from starting.
        _LOGGER.exception("Unable to set up Familieopgaver dashboard resource")
    return True


async def async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload on API action key changes."""
    await hass.config_entries.async_reload(entry.entry_id)


class FamilieopgaverCoordinator(DataUpdateCoordinator[dict]):
    """Fetch one overview for all family member sensors."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.url = entry.data[CONF_URL].rstrip("/")
        self.token = entry.data[CONF_API_TOKEN]
        self._avatar_cache: dict[str, str] = {}

    async def _async_update_data(self) -> dict:
        session = async_get_clientsession(self.hass)
        try:
            async with asyncio.timeout(15):
                async with session.get(
                    f"{self.url}/api/v1/overview",
                    headers={"Authorization": f"Bearer {self.token}"},
                ) as response:
                    if response.status == 401:
                        raise ConfigEntryAuthFailed("Invalid API key")
                    response.raise_for_status()
                    payload = await response.json(content_type=None)
                    if not isinstance(payload, dict) or not isinstance(payload.get("members"), list):
                        raise UpdateFailed("Unexpected API response")
                    # App avatars are private relative PWA paths. Fetch and embed
                    # them server-side so HTTPS dashboards never load HTTP images.
                    # Never expose authentication tokens or app server URLs to the browser.
                    for child in payload.get("children", []):
                        asset = child.get("avatar_url")
                        if not isinstance(asset, str) or not asset.startswith("/pwa/art/"):
                            continue
                        # Restrict to a simple known art filename; no arbitrary URLs.
                        filename = asset.removeprefix("/pwa/art/")
                        if not filename.endswith(".webp") or not filename[:-5].replace("-", "").replace("_", "").isalnum():
                            continue
                        if asset not in self._avatar_cache:
                            try:
                                async with session.get(f"{self.url}{asset}") as picture:
                                    if picture.status == 200 and picture.content_type == "image/webp":
                                        blob = await picture.read()
                                        if len(blob) <= 256 * 1024:
                                            encoded = base64.b64encode(blob).decode("ascii")
                                            self._avatar_cache[asset] = f"data:image/webp;base64,{encoded}"
                            except (aiohttp.ClientError, TimeoutError, ValueError):
                                _LOGGER.warning("Unable to fetch avatar image")
                        if asset in self._avatar_cache:
                            child["avatar_image"] = self._avatar_cache[asset]
                    # Task and reward icons use the exact same app-owned
                    # WebP artwork as the avatars. Fetch unique paths once,
                    # cache them by their canonical path, and return safe data
                    # URIs so HTTPS kiosk screens never access Docker HTTP.
                    artwork_items = [
                        task
                        for child in payload.get("children", [])
                        for task in child.get("tasks", [])
                        if isinstance(task, dict)
                    ]
                    artwork_items.extend(
                        reward for reward in payload.get("rewards", [])
                        if isinstance(reward, dict)
                    )
                    unique_paths = {
                        item.get("icon_url") for item in artwork_items
                        if isinstance(item.get("icon_url"), str)
                    }
                    for asset in unique_paths:
                        # Accept only known task- and reward-art keys.
                        # Do not let API data cause arbitrary HTTP requests.
                        if not (
                            asset.startswith("/pwa/art/task-")
                            or asset.startswith("/pwa/art/reward-")
                        ):
                            continue
                        filename = asset.removeprefix("/pwa/art/")
                        if not filename.endswith(".webp") or not filename[:-5].replace("-", "").isalnum():
                            continue
                        if asset not in self._avatar_cache:
                            try:
                                async with session.get(f"{self.url}{asset}") as picture:
                                    if picture.status == 200 and picture.content_type == "image/webp":
                                        blob = await picture.read()
                                        if len(blob) <= 256 * 1024:
                                            encoded = base64.b64encode(blob).decode("ascii")
                                            self._avatar_cache[asset] = f"data:image/webp;base64,{encoded}"
                            except (aiohttp.ClientError, TimeoutError, ValueError):
                                _LOGGER.warning("Unable to fetch Familieopgaver task/reward icon")
                    for item in artwork_items:
                        asset = item.get("icon_url")
                        if asset in self._avatar_cache:
                            item["icon_image"] = self._avatar_cache[asset]
                    # Shared action artwork is authored and served by the
                    # trusted app. Restrict resource paths to known assets.
                    action_icons = payload.get("action_icons", {})
                    known_icons = {
                        "complete": "/pwa/thumb-troll.png",
                        "redeem": "/pwa/redeem-troll.png",
                    }
                    for action_name, expected_path in known_icons.items():
                        asset = action_icons.get(action_name) if isinstance(action_icons, dict) else None
                        if asset != expected_path:
                            continue
                        if asset not in self._avatar_cache:
                            try:
                                async with session.get(f"{self.url}{asset}") as picture:
                                    if picture.status == 200 and picture.content_type == "image/png":
                                        blob = await picture.read()
                                        if len(blob) <= 64 * 1024:
                                            encoded = base64.b64encode(blob).decode("ascii")
                                            self._avatar_cache[asset] = (
                                                f"data:image/png;base64,{encoded}"
                                            )
                            except (aiohttp.ClientError, TimeoutError, ValueError):
                                _LOGGER.warning("Unable to fetch shared %s action icon", action_name)
                        if asset in self._avatar_cache:
                            payload[f"{action_name}_icon_image"] = self._avatar_cache[asset]
                    # Shared celebrations are app-owned illustrations. The
                    # browser receives only safe cached data URIs, never an
                    # address of the private Docker server.
                    celebrations = payload.get("celebration_icons", {})
                    for name in ("complete", "requested", "approved"):
                        asset = celebrations.get(name) if isinstance(celebrations, dict) else None
                        if asset != f"/pwa/celebration-{name}.webp":
                            continue
                        if asset not in self._avatar_cache:
                            try:
                                async with session.get(f"{self.url}{asset}") as picture:
                                    if picture.status == 200 and picture.content_type == "image/webp":
                                        blob = await picture.read()
                                        if len(blob) <= 256 * 1024:
                                            encoded = base64.b64encode(blob).decode("ascii")
                                            self._avatar_cache[asset] = f"data:image/webp;base64,{encoded}"
                            except (aiohttp.ClientError, TimeoutError, ValueError):
                                _LOGGER.warning("Unable to fetch shared %s celebration image", name)
                        if asset in self._avatar_cache:
                            payload[f"celebration_{name}_image"] = self._avatar_cache[asset]
                    # Supplemental records for history and reward fulfilment.
                    # They do not prevent baseline sensors from updating on failure.
                    for name in ("redemptions", "completions", "week"):
                        try:
                            async with session.get(
                                f"{self.url}/api/v1/{name}",
                                headers={"Authorization": f"Bearer {self.token}"},
                            ) as detail_response:
                                if detail_response.status == 200:
                                    payload[name] = await detail_response.json(content_type=None)
                        except (aiohttp.ClientError, TimeoutError, ValueError):
                            _LOGGER.warning("Unable to load additional Familieopgaver %s data", name)
                    return payload
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise UpdateFailed(f"Cannot load Familieopgaver: {err}") from err


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up integration from a config entry."""
    coordinator = FamilieopgaverCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload integration."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded
