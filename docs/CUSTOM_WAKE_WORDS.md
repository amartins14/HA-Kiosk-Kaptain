# Custom wake words

Kiosk Kaptain's tablets hear the wake word on the tablet itself, with
[microWakeWord](https://github.com/kahrendt/microWakeWord), the same engine ESPHome voice
devices use. The app comes with *Kaptain*, *Okay Nabu*, *Hey Jarvis* and *Hey Mycroft*.
Any other word needs a trained microWakeWord model, which you add once in the panel and
every tablet then downloads.

This guide covers:

1. [What a wake word model is](#what-a-wake-word-model-is)
2. [Getting a ready-made model](#getting-a-ready-made-model)
3. [Training your own](#training-your-own)
4. [Adding it to Kaptain](#adding-it-to-kaptain)
5. [Tuning: the cutoff and sensitivity](#tuning-the-cutoff-and-sensitivity)
6. [Troubleshooting](#troubleshooting)

Needs integration 0.18.0 / app 0.14.0 or later.

## What a wake word model is

A microWakeWord model is two files that belong together:

| File | What it is |
|---|---|
| `name.tflite` | The model itself, a TensorFlow Lite file. Usually 50 to 100 KB. |
| `name.json` | Its description: the wake word, its languages and the settings the tablet needs. |

The description is ESPHome's version 2 format:

```json
{
  "type": "micro",
  "wake_word": "Hey Computer",
  "model": "hey_computer.tflite",
  "trained_languages": ["en"],
  "version": 2,
  "micro": {
    "probability_cutoff": 0.97,
    "feature_step_size": 10,
    "sliding_window_size": 5,
    "tensor_arena_size": 30000
  }
}
```

Kaptain reads these fields:

- `wake_word`: the name shown in the panel and on the tablet (up to 64 characters).
- The `.tflite` file's name (not the `model` field) becomes the wake word's id:
  `hey_computer.tflite` is `hey_computer`. It must not be the id of a built-in word
  (`kaptain`, `okay_nabu`, `hey_jarvis`, `hey_mycroft`, `stop`).
- `probability_cutoff`: how sure the model must be before the tablet wakes. You can
  change it later in the panel.
- `feature_step_size` and `sliding_window_size`: how the model reads audio. Keep what
  the training produced.
- `type` must be `micro` and `version` must be `2`. Version 1 models (the older files
  in the top `models/` folder of ESPHome's collection) are refused.

**openWakeWord models do not work.** openWakeWord is a different engine, used by Home
Assistant's openWakeWord add-on. Its models are also `.tflite` files, but they come
without a `.json` description and are built differently. Many wake word collections
online are openWakeWord models: if a model has no `.json` with `"type": "micro"`, it is
not a microWakeWord model.

## Getting a ready-made model

Start here: someone may have trained your word already.

- **ESPHome's collection**,
  [esphome/micro-wake-word-models](https://github.com/esphome/micro-wake-word-models)
  (Apache 2.0). The official models are in `models/v2/`; the ones Kaptain does not
  ship are *Alexa* and, under `models/v2/experiments/`, a few experimental words such
  as *Hey Home Assistant* and *Okay Computer*. Use the `v2` files.
- **Community collections.** People share models they trained for ESPHome voice
  devices on GitHub; search GitHub for
  [microwakeword](https://github.com/search?q=microwakeword&type=repositories) to find
  them. Some hold hundreds of words. Quality varies a lot: a model trained in a hurry
  may wake on every TV show or miss half of what you say. Check the collection's
  licence, and prefer models whose author says how they tested them (false wakes per
  hour, share of missed words).

To download one model from GitHub, open the `.tflite` file and use *Download raw
file*, then do the same for the `.json` beside it. Keep both, with their original
names.

## Training your own

If nobody has trained your word, you can, but plan for an afternoon of setup and some
trial and error. microWakeWord's author calls training "intended for advanced users":
the first model you make will probably not be good enough to keep.

### What you need

- A computer with Linux, or Windows with WSL 2, or a Mac. An NVIDIA graphics card
  makes training many times faster; without one it still works, slowly.
- About 16 GB of RAM and 30 to 50 GB of free disk for the training data.
- Python and TensorFlow, installed by the tools below.

### The tools

- **microWakeWord's own notebook**:
  [`notebooks/basic_training_notebook.ipynb`](https://github.com/kahrendt/microWakeWord/tree/main/notebooks)
  in the microWakeWord repository. It generates spoken samples of your word with
  [Piper sample generator](https://github.com/rhasspy/piper-sample-generator), downloads
  ready-made background and speech data (from Hugging Face), trains, and writes the
  `.tflite`. It is the reference, and a starting point rather than a finished recipe.
- **Community trainers** wrap the same steps in a Docker container or a script, for
  example for NVIDIA cards or for Apple Silicon Macs. Search GitHub for
  [microwakeword trainer](https://github.com/search?q=microwakeword+trainer&type=repositories).
  They are third-party projects: read what they install before you run them.

Whatever you use, the result must be a version 2 model with its `.json`. If a tool
only gives you the `.tflite`, write the `.json` yourself from the example above, using
the cutoff and window the tool reports.

### Tips for a model that works

- **Pick a word that is easy to tell apart.** Two to four syllables, with sounds that
  are rare in normal talk, work best. A short common word (a name, a single word)
  wakes by mistake more often: the TV or a conversation will say something close to it.
- **Check the generated samples.** Synthetic voices mispronounce unusual words, and
  most sample generators have far fewer voices for languages other than English. Listen
  to a few dozen clips; drop the ones that say something else. A speech-to-text pass
  over all clips (keep only those transcribed as your word) is a quick way to do that.
- **Add real voices if you can.** A few dozen recordings of the people in the home
  saying the word, in the rooms where the tablets are, help more than thousands of
  extra synthetic clips. A model trained only on synthetic voices often learns those
  voices instead of the word, and then misses real people.
- **Test on voices it never heard.** Keep some voices (or real recordings) out of
  training and measure how many of those it catches. Measure false wakes on long
  stretches of TV, music and talk: under one false wake every two hours is a good
  target for a kiosk.
- **Choose the cutoff from the test,** not by guessing: the cutoff that keeps false
  wakes at your target, and still catches most of the held-out clips, goes in the
  `.json` as `probability_cutoff`.

## Adding it to Kaptain

1. In Home Assistant, open the **Kiosk Kaptain** panel and go to the **Voice** tab.
2. Under **Custom wake words**, select **Add wake word**.
3. Choose **both files together**: the `.tflite` and its `.json` (hold Ctrl, or ⌘ on a
   Mac, to select the second file).
4. The word appears in the list, for every tablet. Each tablet downloads it; the line
   under the word says *Ready on this tablet* once the tablet you are looking at has it.
   A tablet with *Use voice* off, or offline, downloads it later.
5. Choose the word under **Wake word**, per tablet, on the Voice tab or on the tablet's
   device page in Home Assistant.

Limits: up to 10 custom wake words, each model up to 1 MB. Adding a model whose
`.tflite` has the same file name again replaces the old one (for a retrained model). **Remove** deletes it from every tablet; a tablet
that used it goes back to no wake word, so choose another one.

## Tuning: the cutoff and sensitivity

Two settings decide how readily a tablet wakes.

**The cutoff** (the number beside each custom wake word, for every tablet). It starts at
the model's own `probability_cutoff`, marked *the model's own*. Choose a higher number
if tablets wake when nobody said the word, a lower one if they often miss you. Move one
step at a time and live with it for a day: 0.97 and 0.99 are very different for most
models.

**Wake word sensitivity** (per tablet: Normal, Lower, Lowest; integration 0.24.0 / app
0.20.0). *Lower* and *Lowest* make the tablet surer still, on top of the cutoff, and for
a little longer. Use them for one tablet in a noisy room (next to the TV) rather than
raising the cutoff for every tablet. While an answer plays, every tablet is one step
less sensitive anyway, because the microphone hears the tablet's own voice.

To see what is happening, open **Recent conversations** on the Voice tab: conversations
that started by mistake show as *No speech heard*.

## Troubleshooting

| What you see | What to do |
|---|---|
| *Choose both files of the wake word* | Select the `.tflite` and the `.json` in the same file dialog. |
| *Only microWakeWord models are supported* or *Only version 2 microWakeWord models are supported* | The `.json` is for another engine or the old format. Get the `v2` files, or the microWakeWord version of the word. |
| *The model (.tflite) is not a TensorFlow Lite file* | The download went wrong (often a web page saved as `.tflite`). Download the raw file again. |
| *… is not valid JSON* | The `.json` is damaged or is a web page saved under that name. Download the raw file again. |
| *… is built into the app already* | The `.tflite` file's name matches a built-in word. Choose that built-in word instead, or rename the `.tflite` file. |
| *The model is too large* | Probably not a microWakeWord model: those are well under 1 MB. |
| A tablet shows an error under the word | The tablet could not load the model. Check that the app is 0.14.0 or later; if so, the model was probably made for a newer microWakeWord than the app supports. |
| *Downloading to this tablet* never ends | Update the app to 0.14.0 or later and check that the tablet is online. |
| Wakes by itself (TV, talk) | Raise the cutoff a step, or set that tablet's sensitivity to *Lower*. If neither helps, the model needs more training (more negative speech, real recordings). |
| Rarely wakes | Lower the cutoff a step; speak toward the tablet. If it only fails for some people, the model has not heard voices like theirs: add real recordings and retrain. |
