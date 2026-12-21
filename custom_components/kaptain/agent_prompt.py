"""The instructions ("prompt") of the conversation agent a tablet's assistant uses.

AI conversation agents (Anthropic, OpenAI, Google, Ollama and others) keep their
instructions under "prompt": in the agent's config subentry, or in older integrations in
the config entry's options. The Voice tab shows and edits them there, so the agent's
behaviour can be tuned beside the conversations it is tuned for. Home Assistant's own
agent has no instructions.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

PROMPT = "prompt"
MAX_PROMPT = 20000


def _where(hass: HomeAssistant, agent: str | None) -> tuple[ConfigEntry, ConfigSubentry | None] | None:
    """The config entry (and subentry) that holds the agent's prompt, or None."""
    if not agent:
        return None
    reg = er.async_get(hass).async_get(agent)
    if reg is None or reg.config_entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(reg.config_entry_id)
    if entry is None:
        return None
    subentry = entry.subentries.get(reg.config_subentry_id) if reg.config_subentry_id else None
    source = subentry.data if subentry is not None else entry.options
    if not isinstance(source.get(PROMPT), str):
        return None
    return entry, subentry


def agent_prompt(hass: HomeAssistant, agent: str | None) -> str | None:
    """The agent's instructions, or None when it has none Kaptain can edit."""
    where = _where(hass, agent)
    if where is None:
        return None
    entry, subentry = where
    return (subentry.data if subentry is not None else entry.options)[PROMPT]


def async_set_agent_prompt(hass: HomeAssistant, agent: str | None, prompt: str) -> None:
    """Save new instructions for the agent; its integration reloads to use them."""
    where = _where(hass, agent)
    if where is None:
        raise HomeAssistantError("This assistant's agent has no instructions to edit")
    entry, subentry = where
    if subentry is not None:
        data: dict[str, Any] = {**subentry.data, PROMPT: prompt}
        changed = hass.config_entries.async_update_subentry(entry, subentry, data=data)
    else:
        changed = hass.config_entries.async_update_entry(entry, options={**entry.options, PROMPT: prompt})
    # Integrations with an update listener reload by themselves; others need it.
    if changed and not entry.update_listeners:
        hass.config_entries.async_schedule_reload(entry.entry_id)
