"""Custom wake words: added on the panel, listed to tablets, downloaded by them."""

import base64
import hashlib

import pytest

from custom_components.kaptain.const import DOMAIN
from custom_components.kaptain.wake_words import InvalidWakeWord, parse

from .helpers import INSTALL_ID, FakeTablet, adopted_tablet

MODEL = b"\x1c\x00\x00\x00TFL3" + b"\x00" * 200
MANIFEST = {
    "type": "micro", "wake_word": "Hey Kaptain", "author": "Kiosk Kaptain", "model": "hey_kaptain.tflite",
    "trained_languages": ["en"], "version": 2,
    "micro": {"probability_cutoff": 0.9, "feature_step_size": 10, "sliding_window_size": 5, "tensor_arena_size": 30000},
}


def _add(msg_id: int, manifest=MANIFEST, model=MODEL) -> dict:
    return {"id": msg_id, "type": "kaptain/wake_words/add", "manifest": manifest, "model": base64.b64encode(model).decode()}


def test_parse_checks_the_description_and_the_model():
    entry = parse(MANIFEST, MODEL)
    assert entry["id"] == "hey_kaptain"
    assert entry["wake_word"] == "Hey Kaptain"
    assert entry["probability_cutoff"] == entry["default_cutoff"] == 0.9
    assert entry["sha256"] == hashlib.sha256(MODEL).hexdigest()
    # Without a model file name the id comes from the wake word.
    assert parse({**MANIFEST, "model": None, "wake_word": "Hi Kaptain!"}, MODEL)["id"] == "hi_kaptain"

    bad = [
        ({**MANIFEST, "type": "openwakeword"}, MODEL, "microWakeWord"),
        ({**MANIFEST, "version": 1}, MODEL, "version 2"),
        ({**MANIFEST, "wake_word": ""}, MODEL, "wake_word"),
        ({**MANIFEST, "micro": {**MANIFEST["micro"], "probability_cutoff": 2}}, MODEL, "probability_cutoff"),
        ({**MANIFEST, "micro": {**MANIFEST["micro"], "sliding_window_size": "5"}}, MODEL, "sliding_window_size"),
        ({**MANIFEST, "model": "okay_nabu.tflite"}, MODEL, "built into the app"),
        ({**MANIFEST, "model": "kaptain.tflite"}, MODEL, "built into the app"),
        (MANIFEST, b"not a model at all, really", "TensorFlow Lite"),
        (MANIFEST, b"\x1c\x00\x00\x00TFL3" + b"\x00" * 1_000_000, "too large"),
        ([1, 2], MODEL, "JSON object"),
    ]
    for manifest, model, message in bad:
        with pytest.raises(InvalidWakeWord, match=message):
            parse(manifest, model)


async def test_custom_wake_word_reaches_tablets_and_is_downloaded(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)

    await admin.send_json(_add(2))
    result = (await admin.receive_json())["result"]
    assert result["wake_word"]["id"] == "hey_kaptain"
    assert [w["id"] for w in result["wake_words"]] == ["hey_kaptain"]

    # Every adopted tablet gets the list (without the model) ...
    event = await tablet.until("wake_words")
    assert event["models"] == [], "sent when the tablet was adopted"
    event = await tablet.until("wake_words")
    [item] = event["models"]
    assert item["id"] == "hey_kaptain" and item["sha256"] == hashlib.sha256(MODEL).hexdigest()
    assert "model" not in item
    # ... and downloads the model itself.
    reply = await tablet.call({"type": "kaptain/wake_words/model", "wake_word_id": "hey_kaptain"})
    assert base64.b64decode(reply["result"]["model"]) == MODEL
    assert (await tablet.call({"type": "kaptain/wake_words/model", "wake_word_id": "nope"}))["error"]["code"] == "not_found"

    # A tablet that connects later gets the list too.
    again = FakeTablet(await hass_ws_client(hass))
    await again.register()
    assert [m["id"] for m in (await again.until("wake_words"))["models"]] == ["hey_kaptain"]

    # Sensitivity: a stricter cutoff goes to the tablets; null brings back the model's own.
    await admin.send_json({"id": 3, "type": "kaptain/wake_words/cutoff", "wake_word_id": "hey_kaptain", "probability_cutoff": 0.97})
    assert (await admin.receive_json())["result"]["wake_words"][0]["probability_cutoff"] == 0.97
    assert (await again.until("wake_words"))["models"][0]["probability_cutoff"] == 0.97
    await admin.send_json({"id": 4, "type": "kaptain/wake_words/cutoff", "wake_word_id": "hey_kaptain", "probability_cutoff": None})
    assert (await admin.receive_json())["result"]["wake_words"][0]["probability_cutoff"] == 0.9

    # Stored across restarts.
    await hass.data[DOMAIN].wake_words.async_flush()
    await admin.send_json({"id": 5, "type": "kaptain/wake_words"})
    assert [w["wake_word"] for w in (await admin.receive_json())["result"]["wake_words"]] == ["Hey Kaptain"]


async def test_removing_a_wake_word_clears_it_on_tablets_using_it(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json(_add(2))
    assert (await admin.receive_json())["success"]
    await admin.send_json({"id": 3, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"voice": {"enabled": True, "wake_word": "hey_kaptain"}}})
    assert (await admin.receive_json())["success"]

    await admin.send_json({"id": 4, "type": "kaptain/wake_words/remove", "wake_word_id": "hey_kaptain"})
    assert (await admin.receive_json())["result"] == {"wake_words": []}
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["wake_word"] is None
    while True:
        event = await tablet.until("wake_words")
        if event["models"] == []:
            break

    await admin.send_json({"id": 5, "type": "kaptain/wake_words/remove", "wake_word_id": "hey_kaptain"})
    assert (await admin.receive_json())["error"]["code"] == "not_found"


async def test_bad_uploads_and_non_admins_are_refused(hass, setup_entry, hass_ws_client, hass_read_only_access_token):
    _tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json(_add(2, model=b"nope" * 10))
    error = (await admin.receive_json())["error"]
    assert error["code"] == "invalid_format" and "TensorFlow Lite" in error["message"]
    await admin.send_json({**_add(3), "model": "***not base64***"})
    assert (await admin.receive_json())["error"]["code"] == "invalid_format"

    user = await hass_ws_client(hass, hass_read_only_access_token)
    await user.send_json(_add(1))
    assert (await user.receive_json())["error"]["code"] == "unauthorized"


async def test_tablet_reports_wake_word_errors(hass, setup_entry, hass_ws_client):
    tablet, _admin = await adopted_tablet(hass, hass_ws_client)
    result = await tablet.call({"type": "kaptain/report", "state": {"voice": {
        "state": "idle", "wake_words": [], "wake_word_errors": [{"id": "hey_kaptain", "error": "could not be loaded"}]}}})
    assert result["success"]
    await hass.async_block_till_done()
    state = hass.data[DOMAIN].runtime[INSTALL_ID].state
    assert state["voice"]["wake_word_errors"] == [{"id": "hey_kaptain", "error": "could not be loaded"}]
