// Shared inputs of the trainer model tests.
//
// The MIDI fixture is a two-bar generated part plus piano and drums; the tests
// never read from `apps/`. The title words are passed in because the model
// itself keeps no user-facing strings.

import { writeMidi, type MidiEvent } from "midi-file";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { prepareSong, type PrepareInput, type TitleLabels } from "@/trainer/model/score";

export const TITLE_LABELS: TitleLabels = {
  melody: "Melody",
  midi: "MIDI",
  bpm: "BPM",
};

let cached: ArrayBuffer | null = null;

/** Bytes of the demo file, as the hub's `/midi` endpoint would serve them. */
export function demoBytes(): ArrayBuffer {
  if (!cached) {
    // `new URL(…, import.meta.url)` cannot be used here: the happy-dom
    // environment replaces the global constructor.
    const path = join(dirname(fileURLToPath(import.meta.url)), "fixtures/trainer-demo.mid");
    const bytes = readFileSync(path);
    cached = bytes.buffer.slice(
      bytes.byteOffset,
      bytes.byteOffset + bytes.byteLength,
    ) as ArrayBuffer;
  }
  return cached.slice(0);
}

/** The demo file in the model, with the demo's own tempo unless overridden. */
export function demoSong(overrides: Partial<PrepareInput> = {}) {
  return prepareSong({
    midi: demoBytes(),
    bpm: 75,
    titleLabels: TITLE_LABELS,
    ...overrides,
  });
}

export interface MarkerSpec {
  ticks: number;
  text: string;
  type?: "marker" | "text";
}

/**
 * Bytes of a one-guitar MIDI file with the given meta markers on the first
 * track, plus one long note that sets the musical length.
 */
export function markerBytes(
  markers: MarkerSpec[],
  { bpm = 120, ticksPerBeat = 480, endTicks = 3840 } = {},
): ArrayBuffer {
  const timed: Array<{ ticks: number; event: MidiEvent }> = [
    {
      ticks: 0,
      event: {
        deltaTime: 0,
        meta: true,
        type: "trackName",
        text: "Guitar",
      },
    },
    {
      ticks: 0,
      event: {
        deltaTime: 0,
        meta: true,
        type: "setTempo",
        microsecondsPerBeat: Math.round(60000000 / bpm),
      },
    },
    {
      ticks: 0,
      event: {
        deltaTime: 0,
        type: "programChange",
        channel: 0,
        programNumber: 25,
      },
    },
    {
      ticks: 0,
      event: {
        deltaTime: 0,
        type: "noteOn",
        channel: 0,
        noteNumber: 60,
        velocity: 80,
      },
    },
    {
      ticks: endTicks,
      event: {
        deltaTime: 0,
        type: "noteOff",
        channel: 0,
        noteNumber: 60,
        velocity: 0,
      },
    },
    {
      ticks: endTicks,
      event: { deltaTime: 0, meta: true, type: "endOfTrack" },
    },
    ...markers.map((marker) => ({
      ticks: marker.ticks,
      event: {
        deltaTime: 0,
        meta: true,
        type: marker.type ?? "marker",
        text: marker.text,
      } as MidiEvent,
    })),
  ];

  timed.sort((a, b) => a.ticks - b.ticks);
  let previous = 0;
  const track = timed.map(({ ticks, event }) => {
    const next = { ...event, deltaTime: ticks - previous };
    previous = ticks;
    return next;
  });

  const bytes = writeMidi({
    header: { format: 1, numTracks: 1, ticksPerBeat },
    tracks: [track],
  });
  return new Uint8Array(bytes).buffer;
}

/** `lane:fret` of every note, the shape the smoke sections compare. */
export function spots(notes: { lane?: number; fret?: number | null }[]): string {
  return notes.map((note) => `${note.lane}:${note.fret}`).join(" ");
}

export interface FixturePart {
  name: string;
  channel: number;
  program: number;
  notes: Array<{ ticks: number; midi: number; durationTicks?: number }>;
}

/** Bytes of a multi-track MIDI file with one part per entry, no conductor. */
export function partsBytes(
  parts: FixturePart[],
  { bpm = 120, ticksPerBeat = 480 } = {},
): ArrayBuffer {
  const tracks = parts.map((part, partIndex) => {
    const timed: Array<{ ticks: number; order: number; event: MidiEvent }> = [
      {
        ticks: 0,
        order: 0,
        event: { deltaTime: 0, meta: true, type: "trackName", text: part.name },
      },
      {
        ticks: 0,
        order: 0,
        event: {
          deltaTime: 0,
          type: "programChange",
          channel: part.channel,
          programNumber: part.program,
        },
      },
    ];
    if (partIndex === 0) {
      timed.push(
        {
          ticks: 0,
          order: 0,
          event: {
            deltaTime: 0,
            meta: true,
            type: "setTempo",
            microsecondsPerBeat: Math.round(60000000 / bpm),
          },
        },
        {
          ticks: 0,
          order: 0,
          event: {
            deltaTime: 0,
            meta: true,
            type: "timeSignature",
            numerator: 4,
            denominator: 4,
            metronome: 24,
            thirtyseconds: 8,
          },
        },
      );
    }
    let end = 0;
    for (const note of part.notes) {
      const off = note.ticks + (note.durationTicks ?? ticksPerBeat);
      end = Math.max(end, off);
      timed.push(
        {
          ticks: note.ticks,
          order: 2,
          event: {
            deltaTime: 0,
            type: "noteOn",
            channel: part.channel,
            noteNumber: note.midi,
            velocity: 80,
          },
        },
        {
          ticks: off,
          order: 1,
          event: {
            deltaTime: 0,
            type: "noteOff",
            channel: part.channel,
            noteNumber: note.midi,
            velocity: 0,
          },
        },
      );
    }
    timed.push({
      ticks: end,
      order: 3,
      event: { deltaTime: 0, meta: true, type: "endOfTrack" },
    });
    timed.sort((a, b) => a.ticks - b.ticks || a.order - b.order);
    let previous = 0;
    return timed.map(({ ticks, event }) => {
      const next = { ...event, deltaTime: ticks - previous };
      previous = ticks;
      return next;
    });
  });

  const bytes = writeMidi({
    header: { format: 1, numTracks: tracks.length, ticksPerBeat },
    tracks,
  });
  return new Uint8Array(bytes).buffer;
}

/**
 * A generated-song shape: two extra guitars before the marked base guitar and
 * a piano. The body order proves the marker wins over the first guitar.
 */
export function melodyTracksBytes({ marker = true } = {}): ArrayBuffer {
  return partsBytes([
    {
      name: "Acoustic Guitar (nylon)",
      channel: 2,
      program: 24,
      notes: [
        { ticks: 0, midi: 48 },
        { ticks: 480, midi: 52 },
      ],
    },
    {
      name: "Electric Guitar (clean)",
      channel: 3,
      program: 27,
      notes: [
        { ticks: 0, midi: 55 },
        { ticks: 480, midi: 59 },
      ],
    },
    {
      name: marker ? "Guitar [FF-MELODY]" : "Guitar",
      channel: 0,
      program: 25,
      notes: [
        { ticks: 0, midi: 60 },
        { ticks: 480, midi: 64 },
      ],
    },
    {
      name: "Piano",
      channel: 1,
      program: 0,
      notes: [
        { ticks: 0, midi: 72 },
        { ticks: 480, midi: 67 },
      ],
    },
  ]);
}
