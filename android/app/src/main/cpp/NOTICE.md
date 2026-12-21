# Third-party code

The wake-word engine in this directory (`CMakeLists.txt`, `MicroWakeWordEngine.*`,
`MicroFrontendWrapper.*`, `MicroWakeWord_jni.cpp`, `Logging.h`) and the Kotlin wrapper
`MicroWakeWord.kt` come from the Home Assistant Android app's `microwakeword` module:
https://github.com/home-assistant/android (Apache License 2.0). Changes for Kiosk Kaptain
are noted at the top of each changed file.

At build time CMake fetches TensorFlow Lite Micro, FlatBuffers, KissFFT, gemmlowp and ruy
(each under its own licence; see their repositories).

The wake-word models in `assets/wakeword/` are microWakeWord models from
https://github.com/esphome/micro-wake-word-models (Apache License 2.0). The "stop" model
in `assets/stopword/` is the microWakeWord model ESPHome's voice devices use, from
https://github.com/kahrendt/microWakeWord/releases/tag/stop (Apache License 2.0).
