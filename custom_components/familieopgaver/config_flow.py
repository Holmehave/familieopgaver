"""Config flow for Familieopgaver."""

from __future__ import annotations

import asyncio
from urllib.parse import urlsplit

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_API_TOKEN, DOMAIN


def _normalize_url(value: str) -> str:
    """Normalize the local instance URL."""
    url = value.strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("Invalid URL")
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise ValueError("Enter the base URL without path or credentials")
    return url


class FamilieopgaverConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Familieopgaver."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return FamilieopgaverOptionsFlow()


    async def async_step_user(self, user_input=None):
        """Set up from the UI."""
        errors = {}
        if user_input is not None:
            try:
                url = _normalize_url(user_input[CONF_URL])
                token = user_input[CONF_API_TOKEN].strip()
                if not token:
                    raise ValueError("Empty token")
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                await self.async_set_unique_id(url.lower())
                self._abort_if_unique_id_configured()
                session = async_get_clientsession(self.hass)
                try:
                    async with asyncio.timeout(10):
                        async with session.get(
                            f"{url}/api/v1/overview",
                            headers={"Authorization": f"Bearer {token}"},
                        ) as response:
                            if response.status == 401:
                                errors["base"] = "invalid_auth"
                            elif response.status != 200:
                                errors["base"] = "cannot_connect"
                            else:
                                payload = await response.json(content_type=None)
                                if not isinstance(payload, dict) or not isinstance(payload.get("members"), list):
                                    errors["base"] = "invalid_response"
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    errors["base"] = "cannot_connect"
                if not errors:
                    return self.async_create_entry(
                        title="Familieopgaver",
                        data={CONF_URL: url, CONF_API_TOKEN: token},
                    )
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default="http://localhost:8097"): str,
                vol.Required(CONF_API_TOKEN): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

class FamilieopgaverOptionsFlow(config_entries.OptionsFlow):
    """Separate action keys, configured only in Home Assistant backend."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data={
                "child_action_token": user_input.get("child_action_token", "").strip(),
                "parent_action_token": user_input.get("parent_action_token", "").strip(),
                "parent_user_ids": user_input.get("parent_user_ids", "").strip(),
            })
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional("child_action_token", default=self.config_entry.options.get("child_action_token", "")):
                    selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
                vol.Optional("parent_action_token", default=self.config_entry.options.get("parent_action_token", "")):
                    selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
                vol.Optional("parent_user_ids", default=self.config_entry.options.get("parent_user_ids", "")): str,
            }),
        )
