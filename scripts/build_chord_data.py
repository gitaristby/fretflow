"""Build the compact guitar chord dictionary served by the backend.

The source export is a large bilingual reference (names, notes, intervals,
urls); the practice page only needs the voicings of one chord at a time. This
script keeps the guitar fingerings and turns the two strings of the export into
per-string arrays, so the browser draws a diagram without parsing `x,0,2,2,2,0`.

Usage:
    python scripts/build_chord_data.py path/to/chords_result.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "backend" / "app" / "data" / "chords.json"
STRING_COUNT = 6
TUNING = "EADGBE"


def normalize_frets(raw: str) -> list[int | None]:
    """`x,0,2,2,2,0` (low E to high E) -> `[None, 0, 2, 2, 2, 0]`."""
    parts = [part.strip() for part in raw.split(",")]
    if len(parts) != STRING_COUNT:
        raise ValueError(f"expected {STRING_COUNT} frets, got {raw!r}")
    frets: list[int | None] = []
    for part in parts:
        if part == "x":
            frets.append(None)
        else:
            value = int(part)
            if value < 0:
                raise ValueError(f"negative fret in {raw!r}")
            frets.append(value)
    return frets


def normalize_fingers(
    frets: list[int | None], raw: str, symbol: str
) -> list[int | None]:
    """Digits of consecutive fretted strings -> one finger per string.

    The export lists a finger only for strings with a positive fret, in the
    same low-to-high order as `frets`; open and muted strings get `None`.
    """
    fretted = sum(1 for fret in frets if fret is not None and fret > 0)
    if len(raw) != fretted:
        raise ValueError(
            f"{symbol}: {len(raw)} fingers for {fretted} fretted strings "
            f"({frets}, {raw!r})"
        )
    fingers: list[int | None] = []
    remaining = iter(raw)
    for fret in frets:
        if fret is not None and fret > 0:
            digit = int(next(remaining))
            if digit not in (1, 2, 3, 4):
                raise ValueError(f"{symbol}: bad finger {digit}")
            fingers.append(digit)
        else:
            fingers.append(None)
    return fingers


def build(source: Path) -> dict:
    raw = json.loads(source.read_text(encoding="utf-8"))
    chords = raw.get("chords") if isinstance(raw, dict) else None
    if not isinstance(chords, dict):
        raise ValueError(f"{source}: missing chords object")

    out_chords: dict[str, list[dict]] = {}
    for symbol in sorted(chords):
        chord = chords[symbol]
        guitar = chord.get("guitar") if isinstance(chord, dict) else None
        voicings = guitar.get("voicings") if isinstance(guitar, dict) else None
        if not isinstance(voicings, list):
            raise ValueError(f"{symbol}: missing guitar.voicings")
        out_voicings: list[dict] = []
        seen: set[str] = set()
        for voicing in voicings:
            frets = normalize_frets(voicing["frets"])
            finger_raw = voicing.get("fingers", "")
            if finger_raw == "0":
                finger_raw = ""
            fingers = normalize_fingers(frets, finger_raw, symbol)
            key = json.dumps([frets, fingers])
            if key in seen:
                continue
            seen.add(key)
            out_voicings.append({"frets": frets, "fingers": fingers})
        if out_voicings:
            out_chords[symbol] = out_voicings

    return {
        "schemaVersion": 1,
        "tuning": TUNING,
        "strings": STRING_COUNT,
        "chords": out_chords,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="path to chords_result.json")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"output file (default: {DEFAULT_OUT})",
    )
    args = parser.parse_args()

    payload = build(args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    args.out.write_text(text + "\n", encoding="utf-8")

    voicings = sum(len(items) for items in payload["chords"].values())
    print(
        f"{args.out}: {len(payload['chords'])} chords, "
        f"{voicings} voicings, {args.out.stat().st_size} bytes"
    )


if __name__ == "__main__":
    main()
