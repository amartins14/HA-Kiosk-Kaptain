"""Shared fixtures."""

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kaptain.const import DOMAIN


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load integrations from custom_components/."""
    yield


@pytest.fixture(autouse=True)
async def core_component(hass):
    """Voice (Assist) needs HA's core component, which a real HA always has."""
    assert await async_setup_component(hass, "homeassistant", {})


@pytest.fixture
async def setup_entry(hass):
    """Set up Kiosk Kaptain with one config entry."""
    entry = MockConfigEntry(domain=DOMAIN, title="Kiosk Kaptain", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
