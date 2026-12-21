"""Config flow: one entry per HA instance, no options yet."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class KaptainConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Kiosk Kaptain."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm and create the single entry."""
        if user_input is not None:
            return self.async_create_entry(title="Kiosk Kaptain", data={})
        return self.async_show_form(step_id="user")
