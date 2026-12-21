"""Voice log: each tablet's recent conversations, for the panel's Voice tab.

For every conversation it keeps what was heard, the answer, whether Home Assistant
answered it by itself or passed it to a conversation agent, and how long each step took.
That shows which words are misheard and where the waiting goes, without digging through
Home Assistant's pipeline debug log (which a restart clears). Kept across restarts, at
most MAX_ENTRIES per tablet; no audio is kept.
"""

from __future__ import annotations

import time
from typing import Any

from homeassistant.components.assist_pipeline import PipelineEvent, PipelineEventType
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

STORAGE_KEY = f"{DOMAIN}.voice_log"
STORAGE_VERSION = 1
MAX_ENTRIES = 50
SAVE_DELAY = 10  # Seconds: conversations come in bursts, write once after them.


class Conversation:
    """One conversation being recorded, from the pipeline's events as they arrive."""

    def __init__(self, wake_word: str | None, source: str) -> None:
        self._t0 = time.monotonic()
        self._marks: dict[str, float] = {}
        self.entry: dict[str, Any] = {
            "started": dt_util.utcnow().isoformat(),
            "source": source,
            "wake_word": wake_word,
            "heard": None,
            "answer": None,
            "local": None,
            "error": None,
            "timings": {},
        }

    def _mark(self, name: str) -> None:
        self._marks.setdefault(name, time.monotonic())

    def _ms(self, start: str, end: str) -> int | None:
        if start in self._marks and end in self._marks:
            return round((self._marks[end] - self._marks[start]) * 1000)
        return None

    @callback
    def on_event(self, event: PipelineEvent) -> None:
        data = event.data or {}
        kind = event.type
        if kind is PipelineEventType.RUN_START:
            self._mark("run_start")
        elif kind is PipelineEventType.STT_START:
            self._mark("stt_start")
        elif kind is PipelineEventType.STT_VAD_END:
            self._mark("speech_end")
        elif kind is PipelineEventType.STT_END:
            self._mark("speech_end")  # When the end of speech came from the tablet, not VAD.
            self._mark("stt_end")
            self.entry["heard"] = (data.get("stt_output") or {}).get("text") or ""
        elif kind is PipelineEventType.INTENT_START:
            self._mark("intent_start")
            self.entry["agent"] = data.get("engine")
        elif kind is PipelineEventType.INTENT_END:
            self._mark("intent_end")
            if "processed_locally" in data:
                self.entry["local"] = bool(data["processed_locally"])
            response = (data.get("intent_output") or {}).get("response") or {}
            self.entry["answer"] = ((response.get("speech") or {}).get("plain") or {}).get("speech") or ""
        elif kind is PipelineEventType.TTS_START:
            self._mark("tts_start")
        elif kind is PipelineEventType.TTS_END:
            self._mark("tts_end")
        elif kind is PipelineEventType.ERROR:
            self.entry["error"] = data.get("message") or data.get("code") or "Error"

    @callback
    def answer_sent(self) -> None:
        """The tablet was told to play the answer."""
        self._mark("answer_sent")

    @callback
    def playing(self) -> bool:
        """The tablet reported the answer's sound started (app 0.19.0+): the person's
        wait ends here. Often after finish(), so the kept entry's timings are updated.
        True when they changed."""
        if "answer_sent" not in self._marks or "answer_playing" in self._marks:
            return False
        self._mark("answer_playing")
        if "end" in self._marks:
            self.entry["timings"] = self._timings()
        return True

    def finish(self) -> dict[str, Any]:
        """The entry to keep, with each step's duration in milliseconds."""
        self._mark("end")
        self._marks.setdefault("run_start", self._t0)
        self.entry["timings"] = self._timings()
        return self.entry

    def _timings(self) -> dict[str, int]:
        timings = {
            # How long the person spoke (from the start of listening to the end of speech).
            "speaking": self._ms("stt_start", "speech_end"),
            # Speech to text after the end of speech.
            "stt": self._ms("speech_end", "stt_end"),
            # The conversation agent (or Home Assistant's own sentence matching).
            "agent": self._ms("intent_start", "intent_end"),
            # Text to speech: until its audio was ready (or started streaming).
            "tts": self._ms("tts_start", "tts_end"),
            # End of speech until the tablet is told to play the answer.
            "wait": self._ms("speech_end", "answer_sent"),
            # From then until its sound starts on the tablet (fetching the audio, the
            # voice's first words, the tablet's buffer).
            "playback": self._ms("answer_sent", "answer_playing"),
            # What the person waits for: end of speech until they hear the answer.
            "heard": self._ms("speech_end", "answer_playing"),
            "total": self._ms("run_start", "end"),
        }
        return {k: v for k, v in timings.items() if v is not None}


class VoiceLog:
    """Recent conversations per tablet, newest first, persisted."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._entries: dict[str, list[dict[str, Any]]] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self._entries = {k: list(v)[:MAX_ENTRIES] for k, v in (data.get("tablets") or {}).items()}

    def _data(self) -> dict[str, Any]:
        return {"tablets": self._entries}

    async def async_flush(self) -> None:
        await self._store.async_save(self._data())

    @callback
    def async_add(self, installation_id: str, entry: dict[str, Any]) -> None:
        entries = self._entries.setdefault(installation_id, [])
        entries.insert(0, entry)
        del entries[MAX_ENTRIES:]
        self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def async_changed(self) -> None:
        """An entry already kept was updated in place."""
        self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def entries(self, installation_id: str) -> list[dict[str, Any]]:
        return list(self._entries.get(installation_id, []))

    @callback
    def async_clear(self, installation_id: str) -> None:
        if self._entries.pop(installation_id, None) is not None:
            self._store.async_delay_save(self._data, SAVE_DELAY)
