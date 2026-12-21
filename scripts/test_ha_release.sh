#!/usr/bin/env bash
# Run the integration tests against a given Home Assistant release, e.g.
#
#   scripts/test_ha_release.sh 2026.12.0
#
# pytest-homeassistant-custom-component pins one HA version per release and is not always
# published for the newest one, so this installs the newest plugin, then the requested HA
# on top, plus the requirements of the HA components Kaptain depends on. Use a fresh
# virtual environment with the Python version that HA release needs (3.14 for 2026.3+).
# Installs go through uv when it is on PATH inside a virtual environment (much faster than
# pip, which CI relies on), and through pip otherwise.
set -euo pipefail

ha_version="${1:?usage: $0 <home-assistant version>}"
cd "$(dirname "$0")/.."

if command -v uv >/dev/null && [ -n "${VIRTUAL_ENV:-}" ]; then
  pip=(uv pip install -q)
else
  pip=(python -m pip install -q)
fi

# requirements_test.txt pins the plugin for the Python 3.13 job (HA 2026.2); here take the
# newest plugin instead, with the rest of that file.
grep -v '^pytest-homeassistant-custom-component' requirements_test.txt > /tmp/kaptain_test_reqs.txt
"${pip[@]}" -U pytest-homeassistant-custom-component -r /tmp/kaptain_test_reqs.txt
"${pip[@]}" "homeassistant==${ha_version}"

# Requirements of every HA component Kaptain loads (pip installs only HA's core ones).
python scripts/ha_component_requirements.py > /tmp/kaptain_ha_reqs.txt
"${pip[@]}" -r /tmp/kaptain_ha_reqs.txt

# Shims for a plugin built for an older HA. Each one does nothing once the plugin matches.
python - <<'PY'
import importlib.util, pathlib
import homeassistant.components.logger as logger

common = pathlib.Path(importlib.util.find_spec("pytest_homeassistant_custom_component").origin).parent / "common.py"
text = common.read_text()
# HA 2026.11 moved _clear_logger_overwrites to logger.helpers.
if not hasattr(logger, "_clear_logger_overwrites") and "    _clear_logger_overwrites,\n)" in text:
    text = text.replace(
        "    _clear_logger_overwrites,\n)",
        ")\nfrom homeassistant.components.logger.helpers import _clear_logger_overwrites",
    )
    common.write_text(text)
    print("shim: logger._clear_logger_overwrites")
PY

python -c "import homeassistant.const as c; print('Home Assistant', c.__version__)"
# HA 2026.11+ aliases httpx on import, which must happen before the plugin imports httpx.
python -c "import sys, homeassistant, pytest; sys.exit(pytest.main(['-q', 'tests']))"
