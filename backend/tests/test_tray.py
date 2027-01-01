"""`scripts/tray.py`: the tray launcher's pure helpers.

The tray icon, the log window and the supervised server need a desktop session;
here we pin the browser URL chosen from the `scripts/run.py` arguments.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import tray  # noqa: E402


def test_target_url_defaults_to_local_hub() -> None:
    assert tray.target_url([]) == "http://127.0.0.1:8000/"


def test_target_url_keeps_explicit_host_and_port() -> None:
    url = tray.target_url(["--host", "localhost", "--port", "9001"])
    assert url == "http://localhost:9001/"
    url = tray.target_url(["--host=192.168.1.5", "--port=9002"])
    assert url == "http://192.168.1.5:9002/"


def test_target_url_binds_wildcard_to_loopback() -> None:
    assert tray.target_url(["--host", "0.0.0.0"]) == "http://127.0.0.1:8000/"


def test_target_url_uses_vite_port_in_dev_mode() -> None:
    assert tray.target_url(["--dev", "--port", "9001"]) == "http://127.0.0.1:5173/"
