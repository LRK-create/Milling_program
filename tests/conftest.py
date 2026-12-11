"""Shared fixtures. Tests never touch the network: PubChem answers come from
responses recorded in tests/data/pubchem/ on 2026-12-11."""

import os
import re
from pathlib import Path

# Before any Qt import: see milling_doe/gui/__init__.py (FreeType on Linux).
import matplotlib.ft2font  # noqa: F401  (imported for its side effect)
import pytest
from PySide6.QtCore import QLocale

from milling_doe.pubchem import Fetch

# Qt widgets in tests render off screen, so they run without a display (CI),
# and use a fixed number format, so tests pass whatever the machine's locale.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QLocale.setDefault(QLocale.c())

RECORDED = Path(__file__).parent / "data" / "pubchem"

_ROUTES = [
    ("name", re.compile(r"/pug/compound/name/([^/]+)/")),
    ("xref", re.compile(r"/pug/compound/xref/RN/([^/]+)/")),
    ("density", re.compile(r"/pug_view/data/compound/(\d+)/JSON")),
]


def recorded_fetch(url: str) -> tuple[int, bytes]:
    """Answer a PubChem URL from the recorded responses; 404 if none."""
    for kind, pattern in _ROUTES:
        match = pattern.search(url)
        if match:
            path = RECORDED / f"{kind}_{match.group(1)}.json"
            if not path.exists():
                return 404, b'{"Fault": {"Code": "PUGREST.NotFound"}}'
            body = path.read_bytes()
            return (404 if b'"Fault"' in body else 200), body
    raise AssertionError(f"test asked for an unexpected URL: {url}")


@pytest.fixture
def fetch() -> Fetch:
    return recorded_fetch
