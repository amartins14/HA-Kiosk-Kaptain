"""The tablet as a Home Assistant voice satellite (Assist satellite entity).

Exists only while the tablet's Voice setting is on. The tablet records 16 kHz, 16-bit
mono audio only while a conversation runs (started by its wake word, its on-screen
microphone, the Talk button or HA) and sends it here over its control connection; HA
runs the chosen Assist pipeline and the tablet plays the spoken answer.

Messages to the tablet (control channel, kind "voice"):
- listen: start recording and send kaptain/voice/start (a conversation started by HA);
- stop: stop recording (HA heard the end of speech);
- speech: HA heard speech start (a follow-up keeps listening only once it has);
- stt: what was heard; response: the answer text; play: an audio URL to play;
- announce: play an announcement (optional chime first), then report it played;
  (the tablet reports kaptain/voice/playing when an answer's sound starts, for the voice log);
- end: the conversation is over; error: it failed, with a message.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, Callable
import logging
from typing import Any

from homeassistant.components import tts
from homeassistant.components.assist_pipeline import (
    PipelineEvent,
    PipelineEventType,
    PipelineStage,
    async_get_pipeline,
    async_update_pipeline,
)
from homeassistant.components.conversation import HOME_ASSISTANT_AGENT
from homeassistant.components.assist_satellite import (
    AssistSatelliteAnnouncement,
    AssistSatelliteConfiguration,
    AssistSatelliteEntity,
    AssistSatelliteEntityFeature,
    AssistSatelliteWakeWord,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .agent_prompt import agent_prompt, async_set_agent_prompt
from .const import DOMAIN
from .entity import KaptainEntity, async_setup_voice_entities
from .registry import TabletRegistry
from .voice_log import Conversation

_LOGGER = logging.getLogger(__name__)

# Longest an announcement or a spoken answer may take before HA stops waiting.
PLAY_TIMEOUT = 120
# Longest a conversation may record without HA hearing the end of speech.
RECORD_TIMEOUT = 30
# Spoken by the Voice tab's volume test.
TEST_SENTENCE = "This is how loud my answers will be."
# How long a follow-up (the tablet listening again after an answer) waits for speech to
# start before it ends quietly.
FOLLOW_UP_WINDOW = 6
# How long any other conversation waits for speech to start. Without it a wake word heard
# by mistake (or a question nobody asked) kept the tablet listening for half a minute.
NO_SPEECH_WINDOW = 8
# An answer that is only one of these (ignoring case, spaces, brackets and punctuation) is
# not spoken: the agent's way to stay quiet, for example when the TV woke the tablet. An
# agent can't answer with nothing at all, so its instructions name a word to answer with.
SILENT_ANSWERS = {"", "silencio", "silêncio", "silence", "ignorar", "ignore"}


def is_silent(answer: str) -> bool:
    """True for an answer that asks the tablet to say nothing."""
    return "".join(c for c in answer.casefold() if c.isalnum()) in SILENT_ANSWERS


# Noise reduction works on 10 ms of 16 kHz 16-bit mono audio at a time.
DENOISE_FRAME = 320


class NoiseReducer:
    """Background noise reduction (speex, as Home Assistant's own voice pipeline uses for
    satellites that ask for it) on a conversation's audio before speech to text.

    Steady noise (a fan, a fridge, traffic hum) is lowered; voices, including a TV's, are
    not removed. Levels 1 to 4 suppress up to 15 to 60 dB, like Home Assistant's
    noise_suppression_level. Audio arrives in chunks of any size: whole 10 ms frames are
    processed and the rest waits for the next chunk.
    """

    def __init__(self, processor: Any) -> None:
        self._processor = processor
        self._rest = b""

    @classmethod
    def create(cls, level: int) -> NoiseReducer | None:
        """A reducer for level 1 to 4; None for 0 (off) or when speex isn't installed."""
        if not level:
            return None
        try:
            from pyspeex_noise import AudioProcessor  # noqa: PLC0415 - Home Assistant's assist_pipeline installs it.
        except ImportError:
            _LOGGER.warning("Background noise reduction is unavailable: pyspeex-noise is not installed")
            return None
        return cls(AudioProcessor(0, -15 * max(1, min(4, int(level)))))

    def process(self, chunk: bytes) -> bytes:
        data = self._rest + chunk
        whole = len(data) - len(data) % DENOISE_FRAME
        self._rest = data[whole:]
        return b"".join(
            self._processor.Process10ms(data[i:i + DENOISE_FRAME]).audio for i in range(0, whole, DENOISE_FRAME)
        )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_voice_entities(
        hass, entry, async_add_entities, Platform.ASSIST_SATELLITE,
        lambda reg, iid: [TabletSatellite(reg, iid)],
    )


class TabletSatellite(KaptainEntity, AssistSatelliteEntity):
    """The tablet's microphone and speaker, for Assist."""

    key = "assist_satellite"
    _attr_supported_features = AssistSatelliteEntityFeature.ANNOUNCE | AssistSatelliteEntityFeature.START_CONVERSATION

    def __init__(self, registry: TabletRegistry, installation_id: str) -> None:
        KaptainEntity.__init__(self, registry, installation_id)
        self._audio: asyncio.Queue[bytes | None] | None = None
        self._played: asyncio.Event | None = None
        self._run_task: asyncio.Task | None = None
        self._answer_url: str | None = None
        self._answer_sent = False
        self._silent = False
        # What the agent writes in its current message, as it writes it (assistant text
        # only), and whether HA streams the answer's sound as the agent writes.
        self._agent_text = ""
        self._agent_role: str | None = None
        self._streaming = False
        # Text the agent wrote before a tool call ("I'll check the lights..."): its thinking.
        # HA streams it into the answer's sound, so that sound is not played; the tablet
        # speaks only the final answer.
        self._thinking = ""
        self._conversation: Conversation | None = None
        # The conversation whose answer plays (it may be logged already when sound starts).
        self._answering: Conversation | None = None
        self._follow_up_timer: Callable[[], None] | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.runtime.satellite = self

    async def async_will_remove_from_hass(self) -> None:
        if self.runtime.satellite is self:
            self.runtime.satellite = None
        self._cancel_follow_up_timer()
        self._end_audio()
        await super().async_will_remove_from_hass()

    # ---- Selectors (the select platform adds them with these unique ids) ---------------

    def _select_entity_id(self, suffix: str) -> str | None:
        return er.async_get(self.hass).async_get_entity_id(Platform.SELECT, DOMAIN, f"{self.installation_id}-{suffix}")

    @property
    def pipeline_entity_id(self) -> str | None:
        return self._select_entity_id("pipeline")

    @property
    def vad_sensitivity_entity_id(self) -> str | None:
        return self._select_entity_id("vad_sensitivity")

    # ---- Wake word: the models the app reports; the choice is a tablet setting -------

    @callback
    def async_get_configuration(self) -> AssistSatelliteConfiguration:
        reported = (self.state_data.get("voice") or {}).get("wake_words") or []
        available = [
            AssistSatelliteWakeWord(id=w["id"], wake_word=w["wake_word"], trained_languages=w.get("trained_languages", []))
            for w in reported
        ]
        chosen = self.tablet.settings["voice"]["wake_word"] if self.tablet else None
        active = [chosen] if chosen and any(w.id == chosen for w in available) else []
        return AssistSatelliteConfiguration(available_wake_words=available, active_wake_words=active, max_active_wake_words=1)

    async def async_set_configuration(self, config: AssistSatelliteConfiguration) -> None:
        wake_word = config.active_wake_words[0] if config.active_wake_words else None
        self.registry.async_configure(self.installation_id, {"voice": {"wake_word": wake_word}})

    # ---- Conversations -----------------------------------------------------------------

    def _send(self, event: str, **data: Any) -> bool:
        channel = self.runtime.channel
        if channel is None:
            return False
        channel({"kind": "voice", "event": event, **data})
        return True

    @callback
    def async_start_from_tablet(
        self, wake_word: str | None, on_end: Callable[[], None] | None = None, follow_up: bool = False
    ) -> None:
        """The tablet started recording (wake word, microphone button, HA's listen, or a
        follow-up after an answer).

        on_end runs once the conversation stops taking audio (it unregisters the binary
        handler the audio arrives through). A follow-up that hears no speech within
        FOLLOW_UP_WINDOW seconds ends quietly: no speech to text, no log entry. Any other
        conversation ends the same way after NO_SPEECH_WINDOW seconds, logged as "No
        speech heard" (a wake word heard by mistake shows up there). HA keeps the
        conversation id for a few minutes, so a follow-up continues the conversation.
        """
        self._end_audio()
        self._cancel_follow_up_timer()
        self._log_finish()
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._audio = queue
        self._conversation = Conversation(wake_word, "follow_up" if follow_up else "wake_word" if wake_word else "tablet")

        denoise = NoiseReducer.create(self.tablet.settings["voice"].get("noise_reduction", 0) if self.tablet else 0)

        async def _stream() -> AsyncIterable[bytes]:
            while True:
                try:
                    async with asyncio.timeout(RECORD_TIMEOUT):
                        chunk = await queue.get()
                except TimeoutError:
                    return
                if chunk is None:
                    return
                if denoise is not None:
                    chunk = denoise.process(chunk)
                    if not chunk:
                        continue
                yield chunk

        async def _run() -> None:
            try:
                await self.async_accept_pipeline_from_satellite(
                    _stream(), start_stage=PipelineStage.STT, wake_word_phrase=wake_word
                )
            except Exception:  # The tablet must always hear that the conversation ended.
                _LOGGER.exception("Voice conversation on %s failed", self.entity_id)
                if self._conversation is not None:
                    self._conversation.entry["error"] = "The conversation failed"
                self._send("error", message="The conversation failed")
                self._send("end")
            finally:
                if self._audio is queue:
                    self._audio = None
                if on_end is not None:
                    on_end()
                self._log_finish()

        @callback
        def _no_speech(_now: Any) -> None:
            self._follow_up_timer = None
            if self._run_task is not task or task.done():
                return
            # Nobody spoke: end this conversation without running speech to text on
            # silence (which can "hear" words that were never said). A follow-up isn't
            # logged; another conversation is, to show wake words heard by mistake.
            if follow_up or self._conversation is None:
                self._conversation = None
            else:
                self._conversation.entry["error"] = "No speech heard"
                self._log_finish()
            self._end_audio()
            task.cancel()
            self.tts_response_finished()  # Back to idle.
            self._send("end", heard=False)

        # Before the run starts: it can hear speech start right away (and stop the timer).
        self._follow_up_timer = async_call_later(self.hass, FOLLOW_UP_WINDOW if follow_up else NO_SPEECH_WINDOW, _no_speech)
        task = self.hass.async_create_background_task(_run(), f"{self.entity_id} conversation")
        self._run_task = task

    def _cancel_follow_up_timer(self) -> None:
        if self._follow_up_timer is not None:
            self._follow_up_timer()
            self._follow_up_timer = None

    @callback
    def async_audio(self, chunk: bytes) -> bool:
        """One chunk of recorded audio. False when no conversation is listening."""
        if self._audio is None:
            return False
        self._audio.put_nowait(chunk)
        return True

    @callback
    def async_played(self) -> None:
        """The tablet finished playing an answer or an announcement."""
        if self._played is not None:
            self._played.set()
        self.tts_response_finished()

    @callback
    def async_playing(self) -> None:
        """The tablet started to play the answer's sound: the voice log notes the time."""
        conversation, self._answering = self._answering, None
        if conversation is not None and conversation.playing():
            self.registry.voice_log.async_changed()

    @callback
    def async_end_audio(self) -> None:
        """The tablet stopped recording by itself."""
        self._end_audio()

    def _end_audio(self) -> None:
        if self._audio is not None:
            self._audio.put_nowait(None)
            self._audio = None

    def _play_answer(self, url: str | None) -> None:
        """Send the spoken answer's URL once per conversation."""
        if url and not self._answer_sent:
            self._answer_sent = True
            self._send("play", url=url)
            self._answering = self._conversation
            if self._conversation is not None:
                self._conversation.answer_sent()

    def _speak(self, text: str) -> str | None:
        """A sound URL for this text in the assistant's voice, or None if that fails."""
        try:
            pipeline = async_get_pipeline(self.hass, self._resolve_pipeline())
            engine = tts.async_resolve_engine(self.hass, pipeline.tts_engine)
            if engine is None:
                return None
            options: dict[str, Any] = {}
            if pipeline.tts_voice is not None:
                options[tts.ATTR_VOICE] = pipeline.tts_voice
            if self.tts_options is not None:
                options.update(self.tts_options)
            stream = tts.async_create_stream(
                self.hass, engine=engine, language=pipeline.tts_language, options=options
            )
        except Exception as err:  # noqa: BLE001 - the streamed sound is the fallback.
            _LOGGER.warning("Could not speak the answer on its own: %s", err)
            return None
        stream.async_set_message(text)
        return stream.url

    def _log_finish(self) -> None:
        """Add the conversation that just ended to the tablet's voice log."""
        conversation, self._conversation = self._conversation, None
        if conversation is not None:
            self.registry.voice_log.async_add(self.installation_id, conversation.finish())

    @callback
    def on_pipeline_event(self, event: PipelineEvent) -> None:
        data = event.data or {}
        if self._conversation is not None:
            self._conversation.on_event(event)
        if event.type is PipelineEventType.RUN_START:
            # The answer's audio URL is known from the start. For a long answer HA renders
            # it while the agent is still writing (tts_start_streaming); the tablet plays
            # it as soon as the agent is done instead of waiting for the whole sound.
            self._answer_url = (data.get("tts_output") or {}).get("url")
            self._answer_sent = False
            self._silent = False
            self._agent_text = ""
            self._agent_role = None
            self._streaming = False
            self._thinking = ""
        elif event.type is PipelineEventType.INTENT_PROGRESS and data.get("tts_start_streaming"):
            # HA streams everything the agent writes into the answer's sound, including
            # thinking before a tool call, which may still come. So the tablet plays
            # nothing until the agent has finished (INTENT_END).
            self._streaming = True
        elif event.type is PipelineEventType.INTENT_PROGRESS and data.get("chat_log_delta"):
            delta = data["chat_log_delta"]
            if role := delta.get("role"):
                if role == "assistant" and self._agent_role != "assistant":
                    self._agent_text = ""  # A new message (after a tool call) starts afresh.
                self._agent_role = role
            if self._agent_role != "assistant":
                return
            if delta.get("tool_calls") and self._agent_text.strip():
                # Words written before a tool call are thinking, not the answer.
                self._thinking = f"{self._thinking} {self._agent_text.strip()}".strip()
                self._agent_text = ""
                self._send("answer_text", text="")
            if content := delta.get("content"):
                self._agent_text += content
                # The tablet shows the answer as it is written (app 0.21.0+; older apps
                # ignore this event).
                self._send("answer_text", text=self._agent_text)
        elif event.type is PipelineEventType.STT_VAD_START:
            self._cancel_follow_up_timer()
            self._send("speech")
        elif event.type in (PipelineEventType.STT_VAD_END, PipelineEventType.STT_END):
            self._cancel_follow_up_timer()
            self._end_audio()
            self._send("stop")
            if event.type is PipelineEventType.STT_END:
                self._send("stt", text=(data.get("stt_output") or {}).get("text") or "")
        elif event.type is PipelineEventType.INTENT_END:
            response = (data.get("intent_output") or {}).get("response") or {}
            speech = ((response.get("speech") or {}).get("plain") or {}).get("speech") or ""
            # continue_conversation: the agent expects a reply (HA sets it when the answer
            # ends with a question). local: Home Assistant answered by itself (a command),
            # where no agent decides; None when the pipeline doesn't say.
            local = data.get("processed_locally")
            if is_silent(speech):
                # The agent chose to say nothing: the tablet plays no answer and goes
                # back to waiting quietly; the voice log notes it.
                self._silent = True
                self._answer_sent = True
                if self._conversation is not None:
                    self._conversation.entry["ignored"] = True
                return
            if self._thinking:
                # The agent thought aloud before a tool call. Keep it in the voice log, but
                # speak only the answer: HA's own sound for it may start with the thinking.
                if self._conversation is not None:
                    self._conversation.entry["thinking"] = self._thinking
                if self._streaming:
                    self._play_answer(self._speak(speech) or self._answer_url)
                # Otherwise HA speaks only the answer itself (TTS_END).
            elif self._streaming:
                # HA's streamed sound holds exactly the answer: play it while it renders.
                self._play_answer(self._answer_url)
            self._send(
                "response",
                text=speech,
                continue_conversation=bool((data.get("intent_output") or {}).get("continue_conversation")),
                local=None if local is None else bool(local),
            )
        elif event.type is PipelineEventType.TTS_END:
            self._play_answer((data.get("tts_output") or {}).get("url"))
        elif event.type is PipelineEventType.ERROR:
            self._cancel_follow_up_timer()
            self._end_audio()
            self._send("error", message=data.get("message") or data.get("code") or "Error")
        elif event.type is PipelineEventType.RUN_END:
            self._cancel_follow_up_timer()
            self._end_audio()
            if self._silent:
                self.tts_response_finished()  # Nothing plays: back to idle now.
            self._send("end")
            self._log_finish()

    async def async_announce(self, announcement: AssistSatelliteAnnouncement) -> None:
        await self._play_announcement(announcement)

    async def async_start_conversation(self, start_announcement: AssistSatelliteAnnouncement) -> None:
        await self._play_announcement(start_announcement)
        self._send("listen")

    async def _play_announcement(self, announcement: AssistSatelliteAnnouncement) -> None:
        self._played = asyncio.Event()
        if not self._send(
            "announce", url=announcement.media_id, preannounce=announcement.preannounce_media_id, text=announcement.message
        ):
            raise ConnectionError("The tablet is offline")
        try:
            async with asyncio.timeout(PLAY_TIMEOUT):
                await self._played.wait()
        except TimeoutError:
            _LOGGER.warning("%s did not report the announcement as played", self.entity_id)
        finally:
            self._played = None

    async def async_test_volume(self, volume: int) -> None:
        """Set the tablet's volume for now (not saved) and speak a test sentence with it."""
        if not self._send("volume", volume=volume):
            raise HomeAssistantError("The tablet is offline")
        await self.async_internal_announce(message=TEST_SENTENCE, preannounce=False)

    # ---- The assistant (pipeline) this tablet uses ------------------------------------

    @callback
    def async_assistant(self) -> dict[str, Any]:
        """The assistant's name, agent and whether it answers what it can by itself first."""
        pipeline = async_get_pipeline(self.hass, self._resolve_pipeline())
        agent = pipeline.conversation_engine
        agent_state = self.hass.states.get(agent) if agent else None
        return {
            "id": pipeline.id,
            "name": pipeline.name,
            "agent": agent,
            "agent_name": agent_state.name if agent_state else agent,
            # Home Assistant's own agent answers everything locally anyway.
            "agent_is_local": agent in (HOME_ASSISTANT_AGENT, "homeassistant"),
            "prefer_local": bool(pipeline.prefer_local_intents),
            "stt": pipeline.stt_engine,
            "tts": pipeline.tts_engine,
            # The agent's instructions, when it has some that can be edited here.
            "prompt": agent_prompt(self.hass, agent),
        }

    def async_set_prompt(self, prompt: str) -> dict[str, Any]:
        """Save new instructions for the assistant's agent."""
        pipeline = async_get_pipeline(self.hass, self._resolve_pipeline())
        async_set_agent_prompt(self.hass, pipeline.conversation_engine, prompt)
        return {**self.async_assistant(), "prompt": prompt}

    async def async_prefer_local(self) -> dict[str, Any]:
        """Let the assistant answer commands it understands by itself, before its agent."""
        pipeline = async_get_pipeline(self.hass, self._resolve_pipeline())
        await async_update_pipeline(self.hass, pipeline, prefer_local_intents=True)
        return self.async_assistant()

    @callback
    def async_listen(self) -> bool:
        """Ask the tablet to start a conversation now (the Talk button)."""
        return self._send("listen")
