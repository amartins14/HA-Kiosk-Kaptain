"""Custom wake words: microWakeWord models added on the panel's Voice tab.

The app ships a few models (Okay Nabu, Hey Jarvis, Hey Mycroft, Kaptain). An administrator can add
more: a microWakeWord model (.tflite) and its description (.json), in the format ESPHome
uses. They are kept in Home Assistant's storage; every adopted tablet gets the list
(id, name, settings and checksum, without the model) and downloads the models it does
not have yet with `kaptain/wake_words/model`. Only then does the tablet report the word,
so the Voice tab and the Assist satellite offer only words the tablet can listen for.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

STORAGE_KEY = f"{DOMAIN}.wake_words"
STORAGE_VERSION = 1

# Ids of the models built into the app (and its "stop" model): a custom model may not
# take one of these.
BUILTIN_IDS = frozenset({"okay_nabu", "hey_jarvis", "hey_mycroft", "kaptain", "stop"})
MAX_MODELS = 10
MAX_MODEL_BYTES = 1_000_000
ID = re.compile(r"^[a-z0-9_]{1,40}$")


class InvalidWakeWord(ValueError):
    """The files are not a microWakeWord model this app can run (message says why)."""


def _slug(text: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")[:40]


def parse(manifest: Any, model: bytes) -> dict[str, Any]:
    """Check an uploaded model and its description; returns the entry to store (no model).

    The description is ESPHome's microWakeWord format, version 2:
    {"type": "micro", "wake_word": "...", "model": "name.tflite", "trained_languages": [...],
     "version": 2, "micro": {"probability_cutoff": 0.9, "feature_step_size": 10,
     "sliding_window_size": 5, "tensor_arena_size": 30000, ...}}
    """
    if not isinstance(manifest, dict):
        raise InvalidWakeWord("The description (.json) must be a JSON object.")
    if manifest.get("type", "micro") != "micro":
        raise InvalidWakeWord("Only microWakeWord models are supported (the description's type must be “micro”).")
    if manifest.get("version", 2) != 2:
        raise InvalidWakeWord("Only version 2 microWakeWord models are supported.")
    wake_word = manifest.get("wake_word")
    if not isinstance(wake_word, str) or not wake_word.strip() or len(wake_word.strip()) > 64:
        raise InvalidWakeWord("The description needs the wake word (wake_word), up to 64 characters.")
    wake_word = wake_word.strip()
    micro = manifest.get("micro")
    if not isinstance(micro, dict):
        raise InvalidWakeWord("The description has no “micro” settings.")
    cutoff = micro.get("probability_cutoff")
    step = micro.get("feature_step_size")
    window = micro.get("sliding_window_size")
    if not isinstance(cutoff, (int, float)) or isinstance(cutoff, bool) or not 0 < cutoff <= 1:
        raise InvalidWakeWord("probability_cutoff must be a number between 0 and 1.")
    if not isinstance(step, int) or isinstance(step, bool) or not 5 <= step <= 40:
        raise InvalidWakeWord("feature_step_size must be a whole number of milliseconds (usually 10).")
    if not isinstance(window, int) or isinstance(window, bool) or not 1 <= window <= 100:
        raise InvalidWakeWord("sliding_window_size must be a whole number from 1 to 100.")
    languages = manifest.get("trained_languages") or []
    if not isinstance(languages, list) or not all(isinstance(lang, str) and len(lang) <= 16 for lang in languages):
        raise InvalidWakeWord("trained_languages must be a list of language codes.")

    name = manifest.get("model")
    model_id = _slug(name.rsplit("/", 1)[-1].removesuffix(".tflite")) if isinstance(name, str) else ""
    model_id = model_id or _slug(wake_word)
    if not ID.match(model_id):
        raise InvalidWakeWord("The model needs a file name made of letters and digits.")
    if model_id in BUILTIN_IDS:
        raise InvalidWakeWord(f"“{model_id}” is built into the app already.")

    if len(model) > MAX_MODEL_BYTES:
        raise InvalidWakeWord("The model is too large (at most 1 MB).")
    # A TensorFlow Lite flatbuffer names its format at bytes 4-8.
    if len(model) < 16 or model[4:8] != b"TFL3":
        raise InvalidWakeWord("The model (.tflite) is not a TensorFlow Lite file.")

    return {
        "id": model_id,
        "wake_word": wake_word,
        "trained_languages": languages[:20],
        "probability_cutoff": round(float(cutoff), 3),
        "default_cutoff": round(float(cutoff), 3),
        "feature_step_size": step,
        "sliding_window_size": window,
        "tensor_arena_size": micro.get("tensor_arena_size") if isinstance(micro.get("tensor_arena_size"), int) else None,
        "sha256": hashlib.sha256(model).hexdigest(),
        "size": len(model),
    }


class WakeWords:
    """The custom wake word models, persisted in HA's storage."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._entries: dict[str, dict[str, Any]] = {}
        self._models: dict[str, str] = {}  # id -> base64 model
        self._listeners: set[Callable[[], None]] = set()

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        for raw in data.get("models", []):
            if not isinstance(raw, dict) or not ID.match(str(raw.get("id", ""))) or "model" not in raw:
                continue
            entry = {k: v for k, v in raw.items() if k != "model"}
            self._entries[entry["id"]] = entry
            self._models[entry["id"]] = raw["model"]

    def _data(self) -> dict[str, Any]:
        return {"models": [{**entry, "model": self._models[i]} for i, entry in self._entries.items()]}

    @callback
    def _async_changed(self) -> None:
        self._store.async_delay_save(self._data, 1)
        for listener in list(self._listeners):
            listener()

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    async def async_flush(self) -> None:
        await self._store.async_save(self._data())

    def catalog(self) -> list[dict[str, Any]]:
        """Every custom model without its file: for tablets (to sync) and the panel."""
        return [dict(entry) for entry in self._entries.values()]

    def model(self, model_id: str) -> str | None:
        """A model file as base64, or None."""
        return self._models.get(model_id)

    @callback
    def async_add(self, manifest: Any, model: bytes) -> dict[str, Any]:
        """Add a model, or replace the one with the same id. Raises InvalidWakeWord."""
        entry = parse(manifest, model)
        if entry["id"] not in self._entries and len(self._entries) >= MAX_MODELS:
            raise InvalidWakeWord(f"At most {MAX_MODELS} custom wake words; remove one first.")
        entry["added"] = dt_util.utcnow().isoformat()
        self._entries[entry["id"]] = entry
        self._models[entry["id"]] = base64.b64encode(model).decode()
        self._async_changed()
        return dict(entry)

    @callback
    def async_set_cutoff(self, model_id: str, cutoff: float | None) -> dict[str, Any] | None:
        """Change how sure the model must be before it wakes; None: the model's own value."""
        entry = self._entries.get(model_id)
        if entry is None:
            return None
        entry["probability_cutoff"] = entry["default_cutoff"] if cutoff is None else round(float(cutoff), 3)
        self._async_changed()
        return dict(entry)

    @callback
    def async_remove(self, model_id: str) -> bool:
        if self._entries.pop(model_id, None) is None:
            return False
        self._models.pop(model_id, None)
        self._async_changed()
        return True
