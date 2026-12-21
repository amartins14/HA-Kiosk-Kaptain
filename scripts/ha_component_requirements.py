"""Print the requirements of every Home Assistant component Kaptain loads.

pip installs only HA's core requirements; each component's own (PyTurboJPEG for camera,
pymicro-vad for assist_pipeline, ...) come from its manifest. Run it with the HA version
under test already installed:

    pip install -r <(python scripts/ha_component_requirements.py)
"""

import json
import pathlib

import homeassistant.components as comps

ROOT = pathlib.Path(__file__).resolve().parent.parent
base = pathlib.Path(comps.__file__).parent
manifest = json.loads((ROOT / "custom_components/kaptain/manifest.json").read_text())
# Platforms Kaptain forwards to are loaded too, not only its manifest dependencies.
todo = list(manifest["dependencies"]) + ["homeassistant", "camera", "image"]
seen: set[str] = set()
reqs: set[str] = set()
while todo:
    name = todo.pop()
    path = base / name / "manifest.json"
    if name in seen or not path.exists():
        continue
    seen.add(name)
    m = json.loads(path.read_text())
    reqs.update(m.get("requirements", []))
    todo += m.get("dependencies", []) + m.get("after_dependencies", [])
print("\n".join(sorted(reqs)))
