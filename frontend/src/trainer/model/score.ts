// MIDI parsing: turns the bytes the hub serves into the song/track/note model.
//
// The parser, the tempo and track overrides, the rule that the hub's layout
// wins and everything unusable falls back to the local one are fixed. The data
// comes from `GET /api/tracks/{id}/midi` and `/layout`; no user-facing text is
// built here.

import { Midi, type Track as MidiTrack } from "@tonejs/midi";

import type { LayoutNote, TrackLayout } from "@/api/types";

import { applyFingerings } from "./fingers";
import {
  MAX_FRET,
  STRINGS,
  assignGuitar,
  makeGuitarNote,
  midiNoteName,
  round,
  type PositionedNote,
} from "./layout";

const DEFAULT_BPM = 120;

/**
 * Track-name marker of the hub's base melody part (the same literal as
 * `score.MELODY_MARKER` in the backend generator). A parser must pick the
 * marked track for the fretboard and strip the marker from the shown name.
 */
export const MELODY_MARKER = "[FF-MELODY]";

/** Tempo override accepted by the model, integer or fractional. */
const MIN_OVERRIDE_BPM = 20;
const MAX_OVERRIDE_BPM = 300;

/**
 * A tick of the file's own time base, without the tempo patch of the model.
 *
 * The hub's layout answers in ticks, so `note.ticks` must stay as parsed even
 * when `bpm` re-times the seconds around it.
 */
export type Tick = number;

/** A note of the parsed file, before any layout. */
export interface Note {
  /** Position of the note inside its track as the parser returned it. */
  noteIndex: number;
  /** Start, in the seconds of the selected tempo. */
  time: number;
  duration: number;
  ticks: Tick;
  midi: number;
  velocity: number;
  /** Scientific pitch name, e.g. "C4". */
  name: string;

  // The neck position is written by `layout.ts` and only exists on the parts
  // the fretboard shows: the other tracks are mixed into the audio as parsed.
  /** Physical string, 0 = low E. */
  lane?: number;
  fret?: number | null;
  finger?: number;
  handBase?: number;
  /** True when the neck cannot hold the note; the stage still shows it. */
  fallback?: boolean;
}

/** One parsed part: the notes plus what the audio and the chooser need. */
export interface Track {
  index: number;
  name: string;
  instrument: string;
  family: string;
  program: number;
  channel: number;
  isDrums: boolean;
  /** True for the part the page may show on the fretboard. */
  isMelody: boolean;
  notes: Note[];
  /** End of the last note, in the seconds of the selected tempo. */
  duration: number;
}

/** One chord written by a MIDI marker, in the time base of the song. */
export interface Chord {
  /** Chord symbol as the marker spells it, e.g. "Am7". */
  symbol: string;
  /** Start, in the seconds of the selected tempo. */
  time: number;
  /** Until the next chord or the end of the musical material. */
  duration: number;
  /** File tick of the marker, without the tempo patch. */
  ticks: Tick;
}

/** Key signature of the file, as the parser reports it. */
export interface KeySignature {
  key: string;
  scale: string;
  ticks?: number;
}

/** The whole file, ready for the stage, the audio engine and the bar ruler. */
export interface Song {
  fileName: string;
  title: string;
  /** Tempo the page asked for, or the file's own when the request is invalid. */
  bpm: number;
  /** `[numerator, denominator]`, e.g. `[4, 4]`. */
  timeSignature: number[];
  keySignature: KeySignature | null;
  /** Chord markers of the first track, sorted by time and without repeats. */
  chords: Chord[];
  /**
   * Musical length without the release tail: the bar grid counts bars from
   * this, so a tail that crosses a bar line never adds an empty bar.
   */
  contentDuration: number;
  /** `contentDuration` plus a short release tail after the last note. */
  duration: number;
  tracks: Track[];
  /** Index of the part to show on the fretboard, or null when there is none. */
  melodyTrackIndex: number | null;
}

/**
 * Words `makeTitle` builds the title from.
 *
 * The model keeps no user-facing strings: the page passes its own, localized by
 * `frontend/src/locales/*`. `{melody} Dm · 90 {bpm}` is the shape of a title
 * made from a generated file name.
 */
export interface TitleLabels {
  melody: string;
  midi: string;
  bpm: string;
}

/** Everything `prepareSong` needs: the bytes and what the page knows about them. */
export interface PrepareInput {
  /** Bytes of `GET /api/tracks/{id}/midi`. */
  midi: ArrayBuffer;
  /** Tempo the page plays the track at (`Track.bpm`); 20–300, else the file's. */
  bpm: number;
  /** Index of the part the page picked; absent means the guitar heuristic. */
  trackIndex?: number | null;
  /** `GET /api/tracks/{id}/layout`, the reference positions. */
  layout?: TrackLayout | null;
  /** Name the hub shows; also the source of the title. */
  fileName?: string;
  /** Localized words of the title. */
  titleLabels: TitleLabels;
}

/** Number inside 20–300, or null when the value means "use the file tempo". */
export function validBpmOverride(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const bpm = Number(value);
  if (!Number.isFinite(bpm)) return null;
  if (bpm < MIN_OVERRIDE_BPM || bpm > MAX_OVERRIDE_BPM) return null;
  return bpm;
}

/** Non-negative integer track index, or null for the heuristic. */
export function validTrackOverride(value: unknown): number | null {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  if (!text) return null;
  const track = Number(text);
  if (!Number.isInteger(track) || track < 0) return null;
  return track;
}

/** Drums are routed to channel 9 and never shown on the fretboard. */
export function isDrumsTrack(track: MidiTrack): boolean {
  return (
    track.channel === 9 ||
    track.instrument?.percussion === true ||
    track.instrument?.family === "drums"
  );
}

/** A track the page may explicitly put on the fretboard. */
export function isDisplayableTrack(track: MidiTrack | undefined | null): boolean {
  if (!track) return false;
  return !isDrumsTrack(track) && track.notes.length > 0;
}

/** True when the raw MIDI track carries the hub's base-melody marker. */
function hasMelodyMarker(name: string | undefined): boolean {
  return typeof name === "string" && name.includes(MELODY_MARKER);
}

/** Track name as the page shows it: the melody marker is an internal mark. */
export function cleanTrackName(name: string): string {
  return name
    .split(MELODY_MARKER)
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
}

/** The old heuristic: a non-drum guitar part, used when no marker exists. */
function isGuitarTrack(track: MidiTrack): boolean {
  return (
    track.instrument?.family === "guitar" ||
    /guitar|гитар/i.test(track.name || "")
  );
}

/** A marker is a chord only when its text matches the generator grammar. */
const CHORD_MARKER = /^[A-G][#b]?(?:maj7|m7|sus4|dim|aug|7|m|5)?$/;

/** Minimal shape of a header meta event the model reads. */
export interface MetaMarker {
  type: string;
  text: string;
  ticks: number;
}

/**
 * Chords from the marker events of the first track.
 *
 * Non-chord markers (section names of an imported file) are ignored, a chord
 * repeated on a later marker is merged into the first one, and the seconds are
 * scaled with the tempo patch like every note time.
 */
export function parseChordMarkers(
  meta: readonly MetaMarker[],
  ticksToSeconds: (ticks: number) => number,
  tempoScale: number,
  endTime: number,
): Chord[] {
  const markers = meta
    .filter(
      (event) =>
        event.type === "marker" &&
        typeof event.text === "string" &&
        CHORD_MARKER.test(event.text.trim()),
    )
    .map((event) => ({
      symbol: event.text.trim(),
      ticks: event.ticks,
      time: retime(round(ticksToSeconds(event.ticks), 5), tempoScale),
    }))
    .sort((a, b) => a.ticks - b.ticks);

  const chords: Chord[] = [];
  for (const marker of markers) {
    if (chords.length && chords[chords.length - 1].symbol === marker.symbol) {
      continue;
    }
    chords.push({ ...marker, duration: 0 });
  }

  for (let index = 0; index < chords.length; index += 1) {
    const next = chords[index + 1]?.time ?? endTime;
    chords[index].duration = Math.max(0, round(next - chords[index].time, 5));
  }

  return chords;
}

/** Chord sounding at `time`, or null before the first one and after the end. */
export function chordAt(chords: readonly Chord[], time: number): Chord | null {
  if (!chords.length || !Number.isFinite(time)) return null;

  let low = 0;
  let high = chords.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (chords[middle].time <= time) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }

  if (found < 0) return null;
  const chord = chords[found];
  return time < chord.time + chord.duration ? chord : null;
}

/** Seconds expressed in the requested tempo; bit-exact when there is no override. */
function retime(seconds: number, tempoScale: number): number {
  return tempoScale === 1 ? seconds : round(seconds * tempoScale, 5);
}

/** End of the last note of a track, in the track's own time base. */
function notesEnd(notes: Note[]): number {
  return notes.reduce((end, note) => Math.max(end, note.time + note.duration), 0);
}

/**
 * Positions of one track from the hub's answer, or null when it cannot be used.
 *
 * The answer is optional and additive (contract B): notes are matched by
 * `(ticks, pitch)`, and one note the answer does not hold means the whole
 * answer describes a different file. A partly applied layout would mix two
 * heuristics on one fretboard, so the caller falls back as a whole.
 */
export function layoutNotes(
  rawNotes: Note[],
  layout: TrackLayout | null | undefined,
  trackIndex: number,
): PositionedNote[] | null {
  const entries = layout?.tracks?.find((item) => item.index === trackIndex)?.notes;
  // No entry for this track is a normal state (an older hub, a part the hub
  // left out), not a bug: the caller falls back without a word.
  if (!Array.isArray(entries)) return null;

  if (entries.length !== rawNotes.length) {
    console.error(
      `layout of track ${trackIndex} has ${entries.length} notes, the file has ${rawNotes.length}`,
    );
    return null;
  }

  const pending = new Map<string, LayoutNote[]>();
  for (const entry of entries) {
    if (!entry || !Number.isInteger(entry.ticks) || !Number.isInteger(entry.pitch)) {
      console.error(`layout of track ${trackIndex} has a broken note`, entry);
      return null;
    }
    const key = `${entry.ticks}:${entry.pitch}`;
    const queue = pending.get(key);
    if (queue) queue.push(entry);
    else pending.set(key, [entry]);
  }

  const notes: PositionedNote[] = [];
  for (const note of rawNotes) {
    const queue = pending.get(`${note.ticks}:${note.midi}`);
    if (!queue || !queue.length) {
      console.error(
        `layout of track ${trackIndex} has no note ${note.ticks}:${note.midi}`,
      );
      return null;
    }
    notes.push(serverNote(note, queue.shift() as LayoutNote));
  }

  return notes;
}

/**
 * One note at the position the hub gave it.
 *
 * The answer numbers strings as a tablature does (1 = high E); the stage draws
 * the thickest string first. A seventh string, a fret past the trainer's neck
 * and a pitch the neck cannot hold are all "out of range" here: the `.gp5`
 * export can spell them, a six-string stage on 22 frets cannot.
 */
export function serverNote(raw: Note, entry: LayoutNote): PositionedNote {
  // The hub numbers strings as a tablature does; a seventh string or a broken
  // value simply does not fit the six-string neck.
  const lane =
    entry.string === null || !Number.isInteger(entry.string)
      ? null
      : STRINGS - entry.string;
  if (lane === null || lane < 0 || lane >= STRINGS) {
    return makeGuitarNote(raw, null);
  }
  if (
    entry.fret === null ||
    !Number.isInteger(entry.fret) ||
    entry.fret < 0 ||
    entry.fret > MAX_FRET
  ) {
    return makeGuitarNote(raw, null);
  }
  return makeGuitarNote(raw, { string: lane, fret: entry.fret });
}

/**
 * The whole file in the model the stage draws.
 *
 * The stored MIDI carries the track's own tempo, so by default the seconds are
 * already right; when the page asks for another tempo the model re-times them
 * by scaling seconds. Guitar layout and fingerings are computed on the file's
 * own times, which keeps them independent of the tempo.
 */
export function prepareSong(input: PrepareInput): Song {
  const fileName = input.fileName ?? "MIDI";
  const midi = new Midi(input.midi);

  // A valid `trackIndex` replaces the guitar heuristic. It is checked against
  // the parsed file, so an index of a missing, drum or empty track falls back.
  const requestedTrack = validTrackOverride(input.trackIndex);
  const displayIndex =
    requestedTrack !== null && isDisplayableTrack(midi.tracks[requestedTrack])
      ? requestedTrack
      : null;

  // The base part is the track carrying the hub's marker. Without one (an old
  // generated file or an import) the old guitar heuristic picks the first
  // displayable guitar; extra guitars never hijack a marked file. An explicit
  // import voice (`displayIndex`) always wins over both rules.
  const markedIndex = midi.tracks.findIndex(
    (track) => isDisplayableTrack(track) && hasMelodyMarker(track.name),
  );
  const guitarIndex = midi.tracks.findIndex(
    (track) => isDisplayableTrack(track) && isGuitarTrack(track),
  );
  const autoIndex =
    markedIndex >= 0 ? markedIndex : guitarIndex >= 0 ? guitarIndex : null;
  const baseIndex = displayIndex ?? autoIndex;

  const fileBpm = midi.header.tempos?.[0]?.bpm ?? DEFAULT_BPM;
  const bpmOverride = validBpmOverride(input.bpm);
  const targetBpm = bpmOverride ?? fileBpm;
  const tempoScale = fileBpm / targetBpm;
  const timeSignature = midi.header.timeSignatures?.[0]?.timeSignature ?? [4, 4];
  const keySignature = midi.header.keySignatures?.[0] ?? null;

  const tracks = midi.tracks.map((track, index): Track => {
    const isDrums = isDrumsTrack(track);

    // Only the chosen base part gets neck positions and the melody flag;
    // every other track is still mixed into the audio as parsed.
    const isMelody = baseIndex !== null && index === baseIndex;

    const rawNotes: Note[] = track.notes
      .map((note, noteIndex) => ({
        noteIndex,
        time: round(note.time, 5),
        duration: Math.max(0.01, note.duration),
        // File ticks: the hub's layout answers in the same time base, and the
        // seconds above are re-timed by the requested tempo.
        ticks: note.ticks,
        midi: note.midi,
        velocity: note.velocity ?? 0.75,
        name: note.name || midiNoteName(note.midi),
      }))
      .sort((a, b) => a.time - b.time || b.midi - a.midi);

    // Only the displayed guitar part needs strings, frets and fingerings.
    // The other tracks are mixed into the audio only, so they keep the parsed
    // notes as they are. The hub is the reference layout; without a usable
    // answer the model lays the part out itself.
    let notes: Note[] = rawNotes;
    if (isMelody) {
      const fromHub = layoutNotes(rawNotes, input.layout, index);
      if (fromHub) {
        applyFingerings(fromHub);
        notes = fromHub;
      } else {
        notes = assignGuitar(rawNotes, MAX_FRET);
      }
    }
    const duration = notesEnd(notes);

    return {
      index,
      name: cleanTrackName(track.name || "") || track.instrument?.name || "",
      instrument: track.instrument?.name || "",
      family: track.instrument?.family || "",
      program: track.instrument?.number ?? 0,
      channel: track.channel ?? 0,
      isDrums,
      isMelody,
      notes,
      duration,
    };
  });

  // Re-time the seconds only after the fretboard layout is done, so frets and
  // fingers never depend on the tempo. A scale of 1 is a no-op.
  for (const track of tracks) {
    for (const note of track.notes) {
      note.time = retime(note.time, tempoScale);
      note.duration = Math.max(0.01, retime(note.duration, tempoScale));
    }
    track.duration = notesEnd(track.notes);
  }

  const duration = Math.max(
    1,
    retime(midi.duration || 0, tempoScale),
    ...tracks.map((track) => track.duration),
  );

  const chords = parseChordMarkers(
    midi.header.meta ?? [],
    (ticks) => midi.header.ticksToSeconds(ticks),
    tempoScale,
    duration,
  );

  const melodyTrackIndex = baseIndex ?? findMelodyTrack(tracks);
  const title = makeTitle(
    fileName,
    targetBpm,
    keySignature,
    bpmOverride !== null,
    input.titleLabels,
  );

  return {
    fileName,
    title,
    bpm: targetBpm,
    timeSignature,
    keySignature,
    chords,
    contentDuration: duration,
    duration: duration + retime(0.3, tempoScale),
    tracks,
    melodyTrackIndex,
  };
}

/** Index of the base track to show on the fretboard, or null if there is none. */
export function findMelodyTrack(tracks: Track[]): number | null {
  // A raw track name still carrying the marker wins; prepared songs strip it
  // and mark the chosen track with `isMelody`.
  const marked = tracks.find(
    (track) =>
      !track.isDrums && hasMelodyMarker(track.name) && track.notes.length > 0,
  );
  if (marked) return marked.index;
  const melody = tracks.find((track) => track.isMelody && track.notes.length);
  return melody ? melody.index : null;
}

/**
 * Title of the song from the file name, with the ready labels of the page.
 *
 * `Melody Dm · 90 BPM` reads friendly where `melody_Dm_90bpm_...` does not; the
 * tempo in such a name is stale once the page asks for another one, so an
 * explicit tempo wins over the parsed number.
 */
export function makeTitle(
  fileName: string,
  bpm: number,
  keySignature: KeySignature | null,
  bpmOverridden: boolean,
  labels: TitleLabels,
): string {
  const base = fileName
    .replace(/^.*[\\/]/, "")
    .replace(/\.(mid|midi)$/i, "")
    .replace(/[_]+/g, " ")
    .trim();

  const generated = base.match(/\b([A-G][#b]?m?)\b.*?\b(\d{2,3})\s*bpm\b/i);
  if (generated) {
    const shownBpm = bpmOverridden ? Math.round(bpm) : generated[2];
    return `${labels.melody} ${generated[1]} · ${shownBpm} ${labels.bpm}`;
  }

  if (base) {
    return base.length > 54 ? `${base.slice(0, 54).trim()}…` : base;
  }

  if (keySignature?.key) {
    return `${keySignature.key} ${keySignature.scale || ""} · ${Math.round(bpm)} ${labels.bpm}`;
  }

  return `${labels.midi} · ${Math.round(bpm)} ${labels.bpm}`;
}
