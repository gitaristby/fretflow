"""Every accompaniment pool key has a capitalized name in both SPA locales."""

from __future__ import annotations

import json
from pathlib import Path

from app.services.generator.core import POOL

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"


def test_every_pool_instrument_is_localized_in_ru_and_en() -> None:
    for filename in ("ru.json", "en.json"):
        messages = json.loads((LOCALES / filename).read_text(encoding="utf-8"))
        names = messages.get("instruments", {})
        for inst in POOL:
            value = names.get(inst.key)
            assert isinstance(value, str) and value.strip(), (
                f"{filename}: instruments.{inst.key} is missing"
            )
            assert value[0].isupper(), (
                f"{filename}: instruments.{inst.key} must be capitalized"
            )
