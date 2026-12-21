"""Voice: the tablet as an Assist satellite (entities, a conversation, announcements)."""

import asyncio
import base64
from unittest.mock import patch
import pytest
from homeassistant.exceptions import HomeAssistantError

from homeassistant.components.assist_pipeline import PipelineEvent, PipelineEventType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.kaptain.const import DOMAIN

from .helpers import INSTALL_ID, adopted_tablet

SATELLITE = "assist_satellite.my_tablet_assist"
PCM = base64.b64encode(b"\x00\x01" * 800).decode()  # 50 ms of 16 kHz audio.


async def _voice(hass, admin, tablet, voice: dict, msg_id: int) -> None:
    await admin.send_json({"id": msg_id, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"voice": voice}})
    assert (await admin.receive_json())["success"]
    await tablet.until("config")
    await hass.async_block_till_done()


async def _report_online(hass, tablet) -> None:
    result = await tablet.call({"type": "kaptain/report", "state": {
        "voice": {"state": "idle", "wake_words": [{"id": "okay_nabu", "wake_word": "Okay Nabu", "trained_languages": ["en"]}]},
    }})
    assert result["success"]
    await hass.async_block_till_done()


async def test_voice_entities_follow_the_setting(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    assert hass.states.get(SATELLITE) is None, "no satellite while Voice is off"
    # Off: the tablet's commands are refused, so nothing records by mistake.
    assert (await tablet.call({"type": "kaptain/voice/start"}))["error"]["code"] == "voice_off"

    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    assert hass.states.get(SATELLITE) is not None
    assert hass.states.get("button.my_tablet_talk") is not None
    assert hass.states.get("select.my_tablet_assistant") is not None
    assert hass.states.get("select.my_tablet_finished_speaking_detection") is not None

    await _voice(hass, admin, tablet, {"enabled": False}, 3)
    assert hass.states.get(SATELLITE) is None
    assert hass.states.get("button.my_tablet_talk") is None


async def test_voice_entities_and_renames_survive_a_reload(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    registry = er.async_get(hass)
    renamed = {}
    for entity_id in (
        SATELLITE,
        "button.my_tablet_talk",
        "select.my_tablet_assistant",
        "select.my_tablet_finished_speaking_detection",
    ):
        new_id = f"{entity_id}_renamed"
        renamed[new_id] = registry.async_update_entity(entity_id, new_entity_id=new_id, name=f"Renamed {new_id}")
    await hass.async_block_till_done()
    # Listen for removals: HA can restore a deleted entry's ID, which would hide a delete.
    events = async_capture_events(hass, er.EVENT_ENTITY_REGISTRY_UPDATED)

    assert await hass.config_entries.async_reload(setup_entry.entry_id)
    await hass.async_block_till_done()

    assert [e.data["entity_id"] for e in events if e.data["action"] == "remove"] == []
    for entity_id, before in renamed.items():
        after = registry.async_get(entity_id)
        assert after is not None, entity_id
        assert (after.id, after.unique_id, after.name) == (before.id, before.unique_id, before.name)
        assert hass.states.get(entity_id) is not None, entity_id


async def test_conversation_runs_the_pipeline_and_plays_the_answer(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)
    heard: list[bytes] = []

    async def fake_pipeline(hass, *, event_callback, stt_stream, wake_word_phrase=None, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for chunk in stt_stream:
            heard.append(chunk)
            if len(heard) == 2:
                event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "what time is it"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_START))
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"intent_output": {
            "response": {"speech": {"plain": {"speech": "It is 12:07"}}}, "continue_conversation": False}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_START))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": "/api/tts_proxy/abc.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start", "wake_word": "Okay Nabu"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    assert len(heard) == 2
    by_event = {e["event"]: e for e in events}
    assert "stop" in by_event, "the tablet is told to stop recording when speech ends"
    assert by_event["stt"]["text"] == "what time is it"
    assert by_event["response"]["text"] == "It is 12:07"
    assert by_event["response"]["local"] is None, "the pipeline didn't say who answered"
    assert by_event["play"]["url"] == "/api/tts_proxy/abc.mp3"
    assert hass.states.get(SATELLITE).state == "responding"

    # Audio after the end is refused, so the tablet stops sending.
    assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["error"]["code"] == "not_listening"
    assert (await tablet.call({"type": "kaptain/voice/played"}))["success"]
    await hass.async_block_till_done()
    assert hass.states.get(SATELLITE).state == "idle"


def test_silent_answers():
    from custom_components.kaptain.assist_satellite import is_silent

    for answer in ("", "(silêncio)", "Silêncio.", " [SILENCIO] ", "…", "ignorar"):
        assert is_silent(answer), answer
    for answer in ("Não percebi, podes repetir?", "Feito.", "Silêncio na sala, já desliguei a TV."):
        assert not is_silent(answer), answer


async def test_an_answer_of_silence_is_not_played(hass, setup_entry, hass_ws_client):
    """The agent answers "(silêncio)" for TV speech: nothing plays and the tablet goes idle."""
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START, {"tts_output": {"url": "/api/tts_proxy/x.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "A lot of people"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_START))
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"intent_output": {
            "response": {"speech": {"plain": {"speech": "(silêncio)"}}}, "continue_conversation": False}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_START))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": "/api/tts_proxy/x.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start", "wake_word": "Okay Nabu"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    kinds = [e["event"] for e in events]
    assert "play" not in kinds and "response" not in kinds
    assert hass.states.get(SATELLITE).state == "idle"
    entry = hass.data[DOMAIN].voice_log.entries(INSTALL_ID)[0]
    assert entry["ignored"] is True
    assert entry["heard"] == "A lot of people"


async def test_thinking_before_a_tool_call_is_not_spoken(hass, setup_entry, hass_ws_client):
    """Words written before a tool call are thinking: only the final answer is spoken and shown."""
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)
    stream_url = "/api/tts_proxy/with-thinking.mp3"

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START, {"tts_output": {"url": stream_url}}))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "Meta-me a luz azul"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_START))
        progress = lambda delta: event_callback(PipelineEvent(PipelineEventType.INTENT_PROGRESS, {"chat_log_delta": delta}))
        progress({"role": "assistant"})
        # Long enough that HA starts streaming before any tool call.
        progress({"content": "Vou tratar disso. A luz do quarto é a única luz da Suite, por isso aplico o azul."})
        event_callback(PipelineEvent(PipelineEventType.INTENT_PROGRESS, {"tts_start_streaming": True}))
        progress({"tool_calls": [{"tool_name": "HassLightSet"}]})
        progress({"role": "tool_result", "content": None})
        progress({"role": "assistant"})
        progress({"content": "Vou tentar outra vez com a cor em inglês."})
        progress({"tool_calls": [{"tool_name": "HassLightSet"}]})
        progress({"role": "tool_result", "content": None})
        progress({"role": "assistant"})
        progress({"content": "Feito, a luz está azul."})
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"intent_output": {
            "response": {"speech": {"plain": {"speech": "Feito, a luz está azul."}}}, "continue_conversation": False}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": stream_url}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    spoken = []

    class FakeStream:
        url = "/api/tts_proxy/answer-only.mp3"

        def async_set_message(self, message):
            spoken.append(message)

    with (
        patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline),
        patch("custom_components.kaptain.assist_satellite.tts.async_resolve_engine", return_value="tts.voice"),
        patch("custom_components.kaptain.assist_satellite.tts.async_create_stream", return_value=FakeStream()),
    ):
        assert (await tablet.call({"type": "kaptain/voice/start", "wake_word": "Okay Nabu"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    plays = [e["url"] for e in events if e["event"] == "play"]
    assert plays == [FakeStream.url], "HA's streamed sound (with the thinking) is never played"
    assert spoken == ["Feito, a luz está azul."]
    texts = [e["text"] for e in events if e["event"] == "answer_text"]
    assert texts[-1] == "Feito, a luz está azul."
    response = next(e for e in events if e["event"] == "response")
    assert response["text"] == "Feito, a luz está azul."
    entry = hass.data[DOMAIN].voice_log.entries(INSTALL_ID)[0]
    assert entry["answer"] == "Feito, a luz está azul."
    assert entry["thinking"].startswith("Vou tratar disso.") and "inglês" in entry["thinking"]
    assert "spoken" not in entry


async def test_talk_button_and_wake_word_choice(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    await hass.services.async_call("button", "press", {"entity_id": "button.my_tablet_talk"}, blocking=True)
    assert (await tablet.until("voice"))["event"] == "listen"

    satellite = hass.data[DOMAIN].rt(INSTALL_ID).satellite
    config = satellite.async_get_configuration()
    assert [w.id for w in config.available_wake_words] == ["okay_nabu"]
    assert config.active_wake_words == []
    config.active_wake_words = ["okay_nabu"]
    await satellite.async_set_configuration(config)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["wake_word"] == "okay_nabu"
    event = await tablet.until("config")
    assert event["config"]["voice"]["wake_word"] == "okay_nabu"


async def test_announcement_waits_for_the_tablet(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    task = hass.async_create_task(hass.services.async_call(
        "assist_satellite", "announce",
        {"entity_id": SATELLITE, "media_id": "http://example.com/doorbell.mp3", "preannounce": False}, blocking=True))
    event = await tablet.until("voice")
    assert event["event"] == "announce"
    assert event["url"] == "http://example.com/doorbell.mp3"
    assert not task.done(), "HA waits until the tablet has played it"
    assert (await tablet.call({"type": "kaptain/voice/played"}))["success"]
    async with asyncio.timeout(5):
        await task


async def test_long_answer_plays_while_the_agent_writes(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)
    url = "/api/tts_proxy/stream.mp3"

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START, {"tts_output": {"url": url}}))
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "tell me a story"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_PROGRESS, {"tts_start_streaming": True}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"intent_output": {
            "response": {"speech": {"plain": {"speech": "Once upon a time..."}}}, "continue_conversation": False}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": url}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))

    order = [e["event"] for e in events]
    assert order.count("play") == 1, "the answer is played once"
    # Played when the agent is done (it might still think before a tool call), but before
    # HA has finished rendering the whole sound.
    assert order.index("play") <= order.index("response")
    assert next(e for e in events if e["event"] == "play")["url"] == url


async def test_volume_test_sets_the_volume_and_speaks(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True, "volume": 30}, 2)
    await _report_online(hass, tablet)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["volume"] == 30

    with patch("homeassistant.components.assist_satellite.entity.AssistSatelliteEntity.async_internal_announce") as announce:
        await admin.send_json({"id": 3, "type": "kaptain/voice/test", "installation_id": INSTALL_ID, "volume": 80})
        assert (await tablet.until("voice")) == {"kind": "voice", "event": "volume", "volume": 80}
        assert (await admin.receive_json())["success"]
    assert announce.call_args.kwargs["preannounce"] is False
    # A test does not change the saved volume.
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["volume"] == 30

    await admin.send_json({"id": 4, "type": "kaptain/voice/test", "installation_id": INSTALL_ID, "volume": 101})
    assert not (await admin.receive_json())["success"]


async def test_voice_log_keeps_what_was_heard_and_the_timings(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "turn on the kitchen light"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_START, {"engine": "conversation.home_assistant"}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"processed_locally": True, "intent_output": {
            "response": {"speech": {"plain": {"speech": "Turned on the light"}}}}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_START))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": "/api/tts_proxy/a.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start", "wake_word": "Okay Nabu"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        while (await tablet.until("voice"))["event"] != "end":
            pass
        await hass.async_block_till_done()

    await admin.send_json({"id": 10, "type": "kaptain/voice/log", "installation_id": INSTALL_ID})
    result = await admin.receive_json()
    assert result["success"]
    [entry] = result["result"]["conversations"]
    assert entry["heard"] == "turn on the kitchen light"
    assert entry["answer"] == "Turned on the light"
    assert entry["local"] is True
    assert entry["agent"] == "conversation.home_assistant"
    assert entry["wake_word"] == "Okay Nabu"
    assert entry["error"] is None
    assert {"stt", "agent", "tts", "wait", "total"} <= set(entry["timings"])
    assert all(v >= 0 for v in entry["timings"].values())

    # Kept across restarts.
    registry = hass.data[DOMAIN]
    await registry.async_flush()
    from custom_components.kaptain.voice_log import VoiceLog
    reloaded = VoiceLog(hass)
    await reloaded.async_load()
    assert reloaded.entries(INSTALL_ID)[0]["heard"] == "turn on the kitchen light"

    await admin.send_json({"id": 11, "type": "kaptain/voice/log/clear", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["success"]
    await admin.send_json({"id": 12, "type": "kaptain/voice/log", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["result"]["conversations"] == []


async def test_voice_log_records_failures_and_keeps_fifty(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    async def failing_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.ERROR, {"code": "stt-no-text-recognized", "message": "No text recognized"}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", failing_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start"}))["success"]
        await hass.async_block_till_done()

    log = hass.data[DOMAIN].voice_log
    [entry] = log.entries(INSTALL_ID)
    assert entry["error"] == "No text recognized"
    assert entry["source"] == "tablet"

    for n in range(60):
        log.async_add(INSTALL_ID, {"heard": str(n)})
    entries = log.entries(INSTALL_ID)
    assert len(entries) == 50
    assert entries[0]["heard"] == "59", "newest first"


async def test_assistant_answers_locally_first_when_asked(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 3, "type": "kaptain/voice/assistant", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["error"]["code"] == "voice_off"

    await _voice(hass, admin, tablet, {"enabled": True}, 4)
    await admin.send_json({"id": 10, "type": "kaptain/voice/assistant", "installation_id": INSTALL_ID})
    result = await admin.receive_json()
    assert result["success"], result
    info = result["result"]
    assert info["name"]
    assert info["agent"] == "conversation.home_assistant"
    assert info["agent_is_local"] is True
    assert info["prefer_local"] is False

    await admin.send_json({"id": 11, "type": "kaptain/voice/assistant/prefer_local", "installation_id": INSTALL_ID})
    result = await admin.receive_json()
    assert result["success"], result
    assert result["result"]["prefer_local"] is True
    from homeassistant.components.assist_pipeline import async_get_pipeline
    assert async_get_pipeline(hass, info["id"]).prefer_local_intents is True


async def test_audio_as_binary_messages(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)
    heard: list[bytes] = []
    pcm = b"\x00\x01" * 640  # 40 ms of 16 kHz audio.

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        async for chunk in stt_stream:
            heard.append(chunk)
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "hello"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        result = await tablet.call({"type": "kaptain/voice/start"})
        assert result["success"]
        handler = result["result"]["binary_handler_id"]
        await tablet.client.send_bytes(bytes([handler]) + pcm)
        await tablet.client.send_bytes(bytes([handler]) + pcm)
        await tablet.client.send_bytes(bytes([handler]))  # The tablet stopped recording.
        while (await tablet.until("voice"))["event"] != "end":
            pass
        await hass.async_block_till_done()

    assert heard == [pcm, pcm]
    assert hass.data[DOMAIN].voice_log.entries(INSTALL_ID)[0]["heard"] == "hello"


async def test_follow_up_without_speech_ends_quietly(hass, setup_entry, hass_ws_client):
    """A follow-up where nobody speaks: no speech to text, no log entry, back to idle."""
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True, "follow_up": True}, 2)
    await _report_online(hass, tablet)
    stt_ran = False

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        nonlocal stt_ran
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for _chunk in stt_stream:
            pass  # Silence: HA's VAD never hears speech start.
        stt_ran = True
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "thank you"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with (patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline),
          patch("custom_components.kaptain.assist_satellite.FOLLOW_UP_WINDOW", 0.05)):
        assert (await tablet.call({"type": "kaptain/voice/start", "follow_up": True}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        assert hass.states.get(SATELLITE).state == "listening"
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    assert events[-1]["heard"] is False
    assert [e["event"] for e in events] == ["end"], "nothing heard, nothing shown"
    assert not stt_ran, "speech to text never runs on the silence"
    assert hass.states.get(SATELLITE).state == "idle"
    assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["error"]["code"] == "not_listening"
    await admin.send_json({"id": 10, "type": "kaptain/voice/log", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["result"]["conversations"] == []


async def test_follow_up_with_speech_runs_and_is_logged(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True, "follow_up": True}, 2)
    await _report_online(hass, tablet)

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        event_callback(PipelineEvent(PipelineEventType.STT_VAD_START))
        await asyncio.sleep(0.1)  # Longer than the window: speech started, so it keeps going.
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "and in the bedroom"}}))
        event_callback(PipelineEvent(PipelineEventType.INTENT_END, {"processed_locally": True, "intent_output": {
            "response": {"speech": {"plain": {"speech": "Turned on the light"}}}}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with (patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline),
          patch("custom_components.kaptain.assist_satellite.FOLLOW_UP_WINDOW", 0.05)):
        assert (await tablet.call({"type": "kaptain/voice/start", "follow_up": True}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    kinds = [e["event"] for e in events]
    assert "stt" in kinds and "response" in kinds, "speech started, so the window did not end it"
    response = next(e for e in events if e["event"] == "response")
    assert response["local"] is True and response["continue_conversation"] is False
    assert "heard" not in events[-1]
    await admin.send_json({"id": 10, "type": "kaptain/voice/log", "installation_id": INSTALL_ID})
    [entry] = (await admin.receive_json())["result"]["conversations"]
    assert entry["heard"] == "and in the bedroom"
    assert entry["source"] == "follow_up"


async def test_follow_up_setting_defaults_off(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["follow_up"] is False


async def test_wake_sensitivity_defaults_normal_and_can_be_lowered(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["wake_sensitivity"] == "normal"
    await _voice(hass, admin, tablet, {"wake_sensitivity": "lowest"}, 3)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["wake_sensitivity"] == "lowest"
    await admin.send_json({"id": 4, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"voice": {"wake_sensitivity": "deaf"}}})
    assert not (await admin.receive_json())["success"]


def test_noise_reducer_processes_whole_frames():
    from custom_components.kaptain.assist_satellite import DENOISE_FRAME, NoiseReducer

    assert NoiseReducer.create(0) is None
    reducer = NoiseReducer.create(2)
    assert reducer is not None
    # 40 ms chunks of 1280 bytes: four whole frames each; odd sizes wait for the rest.
    assert len(reducer.process(bytes(1280))) == 1280
    assert reducer.process(bytes(100)) == b""
    assert len(reducer.process(bytes(DENOISE_FRAME * 2 - 100))) == DENOISE_FRAME * 2


async def test_noise_reduction_defaults_off_and_is_validated(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["noise_reduction"] == 0
    await _voice(hass, admin, tablet, {"noise_reduction": 3}, 3)
    assert hass.data[DOMAIN].tablets[INSTALL_ID].settings["voice"]["noise_reduction"] == 3
    await admin.send_json({"id": 4, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"voice": {"noise_reduction": 9}}})
    assert not (await admin.receive_json())["success"]


async def test_conversation_without_speech_ends_soon_and_is_logged(hass, setup_entry, hass_ws_client):
    """A wake word heard by mistake: nobody speaks, so it ends in seconds, not half a minute."""
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)
    stt_ran = False

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        nonlocal stt_ran
        event_callback(PipelineEvent(PipelineEventType.RUN_START))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        async for _chunk in stt_stream:
            pass  # Silence: HA's VAD never hears speech start.
        stt_ran = True
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with (patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline),
          patch("custom_components.kaptain.assist_satellite.NO_SPEECH_WINDOW", 0.05)):
        assert (await tablet.call({"type": "kaptain/voice/start", "wake_word": "Okay Nabu"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        events = []
        while not events or events[-1]["event"] != "end":
            events.append(await tablet.until("voice"))
        await hass.async_block_till_done()

    assert [e["event"] for e in events] == ["end"] and events[-1]["heard"] is False
    assert not stt_ran
    assert hass.states.get(SATELLITE).state == "idle"
    [entry] = hass.data[DOMAIN].voice_log.entries(INSTALL_ID)
    assert entry["error"] == "No speech heard"
    assert entry["wake_word"] == "Okay Nabu"


async def test_voice_log_times_until_the_answer_is_heard(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _voice(hass, admin, tablet, {"enabled": True}, 2)
    await _report_online(hass, tablet)

    async def fake_pipeline(hass, *, event_callback, stt_stream, **kwargs):
        event_callback(PipelineEvent(PipelineEventType.RUN_START, {"tts_output": {"url": "/api/tts_proxy/a.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.STT_START))
        event_callback(PipelineEvent(PipelineEventType.STT_VAD_START))
        async for _chunk in stt_stream:
            event_callback(PipelineEvent(PipelineEventType.STT_VAD_END))
        event_callback(PipelineEvent(PipelineEventType.STT_END, {"stt_output": {"text": "hello"}}))
        event_callback(PipelineEvent(PipelineEventType.TTS_START))
        event_callback(PipelineEvent(PipelineEventType.TTS_END, {"tts_output": {"url": "/api/tts_proxy/a.mp3"}}))
        event_callback(PipelineEvent(PipelineEventType.RUN_END))

    with patch("homeassistant.components.assist_satellite.entity.async_pipeline_from_audio_stream", fake_pipeline):
        assert (await tablet.call({"type": "kaptain/voice/start"}))["success"]
        assert (await tablet.call({"type": "kaptain/voice/audio", "audio": PCM}))["success"]
        while (await tablet.until("voice"))["event"] != "end":
            pass
        await hass.async_block_till_done()

    [entry] = hass.data[DOMAIN].voice_log.entries(INSTALL_ID)
    assert "heard" not in entry["timings"], "not until the tablet says the sound started"
    await asyncio.sleep(0.02)
    assert (await tablet.call({"type": "kaptain/voice/playing"}))["success"]
    timings = hass.data[DOMAIN].voice_log.entries(INSTALL_ID)[0]["timings"]
    assert timings["playback"] >= 15
    assert timings["heard"] >= timings["wait"] + timings["playback"] - 1
    # Once per answer: a second report changes nothing.
    assert (await tablet.call({"type": "kaptain/voice/playing"}))["success"]
    assert hass.data[DOMAIN].voice_log.entries(INSTALL_ID)[0]["timings"] == timings


async def test_agent_prompt_is_read_and_saved(hass):
    """The instructions of an AI agent, in its config subentry or (older) its options."""
    from homeassistant.config_entries import ConfigSubentryData
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.kaptain.agent_prompt import agent_prompt, async_set_agent_prompt

    reg = er.async_get(hass)
    sub = MockConfigEntry(domain="llm_new", subentries_data=[ConfigSubentryData(
        data={"prompt": "Old.", "model": "m"}, subentry_type="conversation", title="Agent", unique_id=None)])
    sub.add_to_hass(hass)
    subentry_id = next(iter(sub.subentries))
    reg.async_get_or_create("conversation", "llm_new", "a1", config_entry=sub, config_subentry_id=subentry_id,
                            suggested_object_id="new_agent")
    opts = MockConfigEntry(domain="llm_old", options={"prompt": "Before."})
    opts.add_to_hass(hass)
    reg.async_get_or_create("conversation", "llm_old", "a2", config_entry=opts, suggested_object_id="old_agent")

    assert agent_prompt(hass, "conversation.new_agent") == "Old."
    assert agent_prompt(hass, "conversation.old_agent") == "Before."
    assert agent_prompt(hass, "conversation.home_assistant") is None
    assert agent_prompt(hass, None) is None

    async_set_agent_prompt(hass, "conversation.new_agent", "New.")
    assert sub.subentries[subentry_id].data == {"prompt": "New.", "model": "m"}
    async_set_agent_prompt(hass, "conversation.old_agent", "After.")
    assert opts.options == {"prompt": "After."}
    with pytest.raises(HomeAssistantError):
        async_set_agent_prompt(hass, "conversation.home_assistant", "x")
