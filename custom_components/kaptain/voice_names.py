"""Voice names: the names Assist knows rooms and devices by, and words it may be mishearing.

Speech to text writes what a word sounds like, so a room whose name sounds like another
word (or is in another language) is heard as that word and Assist matches nothing. The
fix is another name (an alias) for that room or device, in Home Assistant's own area and
entity registries. This module lists the rooms and the devices exposed to Assist with
their names, suggests words from the tablets' voice logs that look misheard, and adds or
removes aliases.

A word is suggested when it was heard in a conversation Home Assistant did not answer by
itself (it failed, or went to a conversation agent), is not part of any room or device
name, and never appeared in a conversation Home Assistant did answer by itself (those
words are evidently understood: "turn", "on", "brightness" and so on).
"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, entity_registry as er

from .voice_log import VoiceLog

ASSISTANT = "conversation"
MAX_SUGGESTIONS = 8
MIN_LENGTH = 3

# Words too common to be a misheard name, whether or not a local answer used them yet.
COMMON = set("""
a an and are at be by can could do does for from get give go has have he her him his how i if in is it its
me my no not now of off on or our please set she so some than that the their them then there these they this
those to too turn up was we were what when where which who why will with would you your yes ok okay hey
all any every much many more less make let lights light switch open close start stop show tell
""".split())

WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


def _aliases(aliases: Any) -> list[str]:
    """The other names as text. Newer Home Assistant also keeps a marker for the entity's
    own name among an entity's aliases; that is not another name."""
    return sorted(a for a in aliases if isinstance(a, str) and a)


def _words(text: str | None) -> list[str]:
    return [w.lower() for w in WORD.findall(text or "")]


@callback
def async_names(hass: HomeAssistant) -> dict[str, Any]:
    """Rooms and devices exposed to Assist, with their names and other names."""
    areas = [
        {"area_id": a.id, "name": a.name, "aliases": _aliases(a.aliases)}
        for a in ar.async_get(hass).async_list_areas()
    ]
    entities = []
    registry = er.async_get(hass)
    for state in hass.states.async_all():
        if not async_should_expose(hass, ASSISTANT, state.entity_id):
            continue
        entry = registry.async_get(state.entity_id)
        entities.append({
            "entity_id": state.entity_id,
            "name": state.name,
            "aliases": _aliases(entry.aliases if entry else ()),
            "area_id": entry.area_id if entry else None,
            "registered": entry is not None,
        })
    areas.sort(key=lambda a: a["name"].lower())
    entities.sort(key=lambda e: e["name"].lower())
    return {"areas": areas, "entities": entities}


def suggestions(log: VoiceLog, names: dict[str, Any], installation_ids: list[str]) -> list[dict[str, Any]]:
    """Words that look misheard, most frequent first, with a sentence each was heard in."""
    known: set[str] = set(COMMON)
    for item in names["areas"] + names["entities"]:
        for name in [item["name"], *item["aliases"]]:
            known.update(_words(name))
    understood: set[str] = set()
    missed: list[str] = []
    for installation_id in installation_ids:
        for entry in log.entries(installation_id):
            heard = entry.get("heard")
            if not heard:
                continue
            if entry.get("local") and not entry.get("error"):
                understood.update(_words(heard))
            else:
                missed.append(heard)
    counts: Counter[str] = Counter()
    examples: dict[str, str] = {}
    for heard in missed:
        for word in set(_words(heard)):
            if len(word) < MIN_LENGTH or word in known or word in understood:
                continue
            counts[word] += 1
            examples.setdefault(word, heard)
    return [
        {"word": word, "count": count, "example": examples[word]}
        for word, count in counts.most_common(MAX_SUGGESTIONS)
    ]


@callback
def async_set_aliases(hass: HomeAssistant, *, area_id: str | None, entity_id: str | None, aliases: list[str]) -> None:
    """Replace a room's or a device's other names. Raises KeyError if it does not exist."""
    clean = []
    for alias in aliases:
        alias = " ".join(alias.split())
        if alias and alias.lower() not in (a.lower() for a in clean):
            clean.append(alias)
    if area_id is not None:
        areas = ar.async_get(hass)
        if areas.async_get_area(area_id) is None:
            raise KeyError(area_id)
        areas.async_update(area_id, aliases=set(clean))
        return
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id or "")
    if entry is None:
        raise KeyError(entity_id)
    # Newer Home Assistant keeps entity aliases as an ordered list that can hold a marker
    # for the entity's own name; older ones as a set. Keep that form and the marker.
    if isinstance(entry.aliases, list):
        new: Any = [a for a in entry.aliases if not isinstance(a, str)] + clean
    else:
        new = set(clean)
    registry.async_update_entity(entry.entity_id, aliases=new)
