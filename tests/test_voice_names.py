"""Voice names: rooms and Assist devices with their other names, and misheard words."""

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.helpers import area_registry as ar, entity_registry as er

from custom_components.kaptain.const import DOMAIN

from .helpers import INSTALL_ID, adopted_tablet


async def _names(admin, msg_id: int) -> dict:
    await admin.send_json({"id": msg_id, "type": "kaptain/voice/names"})
    result = await admin.receive_json()
    assert result["success"], result
    return result["result"]


async def test_names_list_rooms_and_exposed_devices(hass, setup_entry, hass_ws_client):
    _tablet, admin = await adopted_tablet(hass, hass_ws_client)
    area = ar.async_get(hass).async_create("Lounge", aliases={"Living room"})
    entry = er.async_get(hass).async_get_or_create("light", "test", "ceiling", suggested_object_id="ceiling")
    hass.states.async_set(entry.entity_id, "on", {"friendly_name": "Ceiling"})
    hass.states.async_set("light.hidden", "on", {"friendly_name": "Hidden"})
    async_expose_entity(hass, "conversation", entry.entity_id, True)
    async_expose_entity(hass, "conversation", "light.hidden", False)

    names = await _names(admin, 10)
    lounge = next(a for a in names["areas"] if a["area_id"] == area.id)
    assert lounge["name"] == "Lounge"
    assert lounge["aliases"] == ["Living room"]
    ids = [e["entity_id"] for e in names["entities"]]
    assert entry.entity_id in ids
    assert "light.hidden" not in ids, "only devices exposed to Assist"


async def test_misheard_words_are_suggested(hass, setup_entry, hass_ws_client):
    _tablet, admin = await adopted_tablet(hass, hass_ws_client)
    ar.async_get(hass).async_create("Lounge")
    log = hass.data[DOMAIN].voice_log
    # Understood by Home Assistant itself: its words are not suggested.
    log.async_add(INSTALL_ID, {"heard": "Turn on the lounge brightness", "local": True, "error": None})
    # Not understood: "zorbly" twice, "lounge" is a room, "brightness" was understood.
    log.async_add(INSTALL_ID, {"heard": "Turn on the zorbly brightness", "local": False, "error": None})
    log.async_add(INSTALL_ID, {"heard": "Zorbly lounge off", "local": None, "error": "No intent matched"})
    log.async_add(INSTALL_ID, {"heard": "", "local": None, "error": "No text recognized"})

    names = await _names(admin, 10)
    words = {s["word"]: s for s in names["suggestions"]}
    assert set(words) == {"zorbly"}
    assert words["zorbly"]["count"] == 2
    assert "zorbly" in words["zorbly"]["example"].lower()


async def test_adding_and_removing_other_names(hass, setup_entry, hass_ws_client):
    _tablet, admin = await adopted_tablet(hass, hass_ws_client)
    area = ar.async_get(hass).async_create("Lounge")
    entry = er.async_get(hass).async_get_or_create("light", "test", "ceiling", suggested_object_id="ceiling")
    hass.states.async_set(entry.entity_id, "on", {"friendly_name": "Ceiling"})

    await admin.send_json({"id": 10, "type": "kaptain/voice/names/set", "area_id": area.id,
                           "aliases": ["Zorbly", " zorbly ", "Front  room", ""]})
    result = await admin.receive_json()
    assert result["success"], result
    assert set(ar.async_get(hass).async_get_area(area.id).aliases) == {"Zorbly", "Front room"}

    await admin.send_json({"id": 11, "type": "kaptain/voice/names/set", "entity_id": entry.entity_id, "aliases": ["Big lamp"]})
    assert (await admin.receive_json())["success"]
    assert "Big lamp" in er.async_get(hass).async_get(entry.entity_id).aliases

    await admin.send_json({"id": 12, "type": "kaptain/voice/names/set", "area_id": area.id, "aliases": []})
    assert (await admin.receive_json())["success"]
    assert not set(ar.async_get(hass).async_get_area(area.id).aliases)

    await admin.send_json({"id": 13, "type": "kaptain/voice/names/set", "area_id": "nope", "aliases": ["x"]})
    assert (await admin.receive_json())["error"]["code"] == "not_found"
    await admin.send_json({"id": 14, "type": "kaptain/voice/names/set", "aliases": ["x"]})
    assert (await admin.receive_json())["error"]["code"] == "invalid_format"
