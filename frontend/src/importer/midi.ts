// Parsing of an uploaded MIDI file for the import page.
//
// The hub validates and stores the upload on the backend (`services/imports`);
// the page parses the same bytes again for the voice table and preview. Voice
// ids are `"{trackIndex}:{channel}"`, where `trackIndex` is the MTrk index in
// the original file (meta-only tracks included): the backend uses the same
// indexes when it assembles the final file.

import { Midi } from "@tonejs/midi";

// The fretboard spans E2 (40) to D6 (86) across 22 frets.
export const FRETBOARD_MIN_MIDI = 40;
export const FRETBOARD_MAX_MIDI = 86;

const DEFAULT_BPM = 120;
const DEFAULT_TIME_SIGNATURE: [number, number] = [4, 4];
const DEFAULT_FAMILY = "piano";

const GM_FAMILIES = [
  "piano",
  "chromatic percussion",
  "organ",
  "guitar",
  "bass",
  "strings",
  "ensemble",
  "brass",
  "reed",
  "pipe",
  "synth lead",
  "synth pad",
  "synth effects",
  "ethnic",
  "percussive",
  "sound effects",
] as const;

export type ImportWarning =
  | "noTempo"
  | "multipleTempos"
  | "oddTimeSignature"
  | "multipleTimeSignatures";

export interface ImporterNote {
  time: number;
  duration: number;
  midi: number;
  velocity: number;
}

export interface ImporterVoice {
  id: string;
  trackIndex: number;
  channel: number;
  trackName: string;
  split: boolean;
  family: string;
  instrument: string;
  program: number;
  isDrums: boolean;
  notes: ImporterNote[];
  duration: number;
  outOfRange: number;
}

export interface ImportFileModel {
  fileName: string;
  bpm: number;
  timeSignature: string;
  duration: number;
  voices: ImporterVoice[];
  warnings: ImportWarning[];
}

interface RawNote {
  startTick: number;
  durationTicks: number;
  midi: number;
  velocity: number;
}

interface RawTrack {
  index: number;
  name: string;
  notesByChannel: Map<number, RawNote[]>;
  programs: Map<number, number>;
}

interface ActiveNote {
  tick: number;
  velocity: number;
}

function toBytes(buffer: ArrayBuffer): Uint8Array {
  return new Uint8Array(buffer);
}

function readUint16(bytes: Uint8Array, offset: number): number {
  return (bytes[offset] << 8) | bytes[offset + 1];
}

function readUint32(bytes: Uint8Array, offset: number): number {
  return (
    bytes[offset] * 0x1000000 +
    ((bytes[offset + 1] << 16) | (bytes[offset + 2] << 8) | bytes[offset + 3])
  );
}

function readAscii(bytes: Uint8Array, offset: number, length: number): string {
  let result = "";
  for (let index = 0; index < length; index += 1) {
    result += String.fromCharCode(bytes[offset + index] ?? 0);
  }
  return result;
}

function readVarInt(bytes: Uint8Array, state: { pos: number }): number {
  let value = 0;
  while (state.pos < bytes.length) {
    const byte = bytes[state.pos];
    state.pos += 1;
    value = (value << 7) | (byte & 0x7f);
    if ((byte & 0x80) === 0) {
      return value;
    }
  }
  return value;
}

function decodeText(bytes: Uint8Array): string {
  try {
    return new TextDecoder("utf-8", { fatal: false }).decode(bytes).trim();
  } catch {
    return "";
  }
}

function noteKey(channel: number, midi: number): number {
  return channel * 128 + midi;
}

function parseTrack(data: Uint8Array, trackIndex: number): RawTrack {
  const state = { pos: 0 };
  const notesByChannel = new Map<number, RawNote[]>();
  const programs = new Map<number, number>();
  const activeNotes = new Map<number, ActiveNote[]>();
  let name = "";
  let runningStatus = 0;
  let tick = 0;

  function ensureChannelNotes(channel: number): RawNote[] {
    let list = notesByChannel.get(channel);
    if (list === undefined) {
      list = [];
      notesByChannel.set(channel, list);
    }
    return list;
  }

  function noteOn(channel: number, midi: number, velocity: number): void {
    const key = noteKey(channel, midi);
    let queue = activeNotes.get(key);
    if (queue === undefined) {
      queue = [];
      activeNotes.set(key, queue);
    }
    queue.push({ tick, velocity });
  }

  function noteOff(channel: number, midi: number): void {
    const key = noteKey(channel, midi);
    const queue = activeNotes.get(key);
    if (!queue?.length) {
      return;
    }
    const started = queue.shift() as ActiveNote;
    if (queue.length === 0) {
      activeNotes.delete(key);
    }
    ensureChannelNotes(channel).push({
      startTick: started.tick,
      durationTicks: Math.max(0, tick - started.tick),
      midi,
      velocity: started.velocity,
    });
  }

  while (state.pos < data.length) {
    tick += readVarInt(data, state);
    if (state.pos >= data.length) {
      break;
    }

    let status = data[state.pos];
    if (status < 0x80) {
      if (runningStatus === 0) {
        break;
      }
      status = runningStatus;
    } else {
      state.pos += 1;
      if (status >= 0xf0) {
        runningStatus = 0;
      } else {
        runningStatus = status;
      }
    }

    if (status === 0xff) {
      if (state.pos >= data.length) {
        break;
      }
      const metaType = data[state.pos];
      state.pos += 1;
      const length = readVarInt(data, state);
      const start = state.pos;
      const end = Math.min(data.length, start + length);
      if (metaType === 0x03 && !name) {
        name = decodeText(data.subarray(start, end));
      }
      state.pos = end;
      if (metaType === 0x2f) {
        break;
      }
      continue;
    }

    if (status === 0xf0 || status === 0xf7) {
      const length = readVarInt(data, state);
      state.pos = Math.min(data.length, state.pos + length);
      continue;
    }

    if (status >= 0xf1 && status <= 0xfe) {
      const commonLength =
        status === 0xf2 ? 2 : status === 0xf1 || status === 0xf3 ? 1 : 0;
      state.pos = Math.min(data.length, state.pos + commonLength);
      continue;
    }

    const type = status >> 4;
    const channel = status & 0x0f;
    const dataLength = type === 0x0c || type === 0x0d ? 1 : 2;
    if (state.pos + dataLength > data.length) {
      break;
    }
    const data1 = data[state.pos];
    const data2 = dataLength > 1 ? data[state.pos + 1] : 0;
    state.pos += dataLength;

    if (type === 0x09 && data2 > 0) {
      noteOn(channel, data1, data2);
    } else if (type === 0x08 || type === 0x09) {
      noteOff(channel, data1);
    } else if (type === 0x0c && !programs.has(channel)) {
      programs.set(channel, data1);
    }
  }

  return {
    index: trackIndex,
    name,
    notesByChannel,
    programs,
  };
}

interface RawFile {
  format: number;
  trackCount: number;
  tracks: RawTrack[];
}

function parseRawTracks(buffer: ArrayBuffer): RawFile {
  const bytes = toBytes(buffer);
  if (bytes.length < 14 || readAscii(bytes, 0, 4) !== "MThd") {
    throw new Error("Invalid MIDI header");
  }

  const headerLength = readUint32(bytes, 4);
  const format = readUint16(bytes, 8);
  const trackCount = readUint16(bytes, 10);
  let offset = 8 + headerLength;
  const tracks: RawTrack[] = [];

  while (offset + 8 <= bytes.length) {
    const chunkType = readAscii(bytes, offset, 4);
    const chunkLength = readUint32(bytes, offset + 4);
    const start = offset + 8;
    const end = start + chunkLength;
    if (end > bytes.length) {
      break;
    }
    if (chunkType === "MTrk") {
      tracks.push(parseTrack(bytes.subarray(start, end), tracks.length));
    }
    offset = end;
  }

  return { format, trackCount, tracks };
}

function readTempo(midi: Midi): { bpm: number; warnings: ImportWarning[] } {
  const tempos = midi.header.tempos ?? [];
  const warnings: ImportWarning[] = [];
  let bpm = DEFAULT_BPM;

  if (tempos.length === 0) {
    warnings.push("noTempo");
  } else {
    bpm = tempos[0].bpm;
    const unique = new Set(tempos.map((tempo) => Math.round(tempo.bpm * 1000)));
    if (unique.size > 1) {
      warnings.push("multipleTempos");
    }
  }

  return { bpm, warnings };
}

function readTimeSignature(midi: Midi): {
  timeSignature: string;
  warnings: ImportWarning[];
} {
  const signatures = midi.header.timeSignatures ?? [];
  const signature =
    signatures.length > 0
      ? signatures[0].timeSignature
      : DEFAULT_TIME_SIGNATURE;
  const [numerator, denominator] = signature;
  const warnings: ImportWarning[] = [];
  const unique = new Set(
    signatures.map((item) => item.timeSignature.join("/")),
  );
  if (unique.size > 1) {
    warnings.push("multipleTimeSignatures");
  }
  const anyOdd = signatures.some(
    (item) => item.timeSignature[0] !== 4 || item.timeSignature[1] !== 4,
  );
  if (anyOdd || numerator !== 4 || denominator !== 4) {
    warnings.push("oddTimeSignature");
  }
  return {
    timeSignature: `${numerator}/${denominator}`,
    warnings,
  };
}

interface InstrumentInfo {
  name: string;
  family: string;
}

function collectInstrumentInfo(midi: Midi): Map<string, InstrumentInfo> {
  const info = new Map<string, InstrumentInfo>();
  for (const track of midi.tracks) {
    const key = `${track.channel}:${track.instrument.number}`;
    if (!info.has(key)) {
      info.set(key, {
        name: track.instrument.name,
        family: track.instrument.family,
      });
    }
  }
  return info;
}

function familyForProgram(program: number): string {
  const index = Math.floor(Math.max(0, Math.min(127, program)) / 8);
  return GM_FAMILIES[index] ?? DEFAULT_FAMILY;
}

function countOutOfRange(notes: ImporterNote[]): number {
  let count = 0;
  for (const note of notes) {
    if (note.midi < FRETBOARD_MIN_MIDI || note.midi > FRETBOARD_MAX_MIDI) {
      count += 1;
    }
  }
  return count;
}

function buildVoices(
  rawTracks: RawTrack[],
  midi: Midi,
  instruments: Map<string, InstrumentInfo>,
): ImporterVoice[] {
  const voices: ImporterVoice[] = [];
  const ticksToSeconds = (ticks: number) => midi.header.ticksToSeconds(ticks);

  for (const track of rawTracks) {
    const channelNotes = [...track.notesByChannel.entries()]
      .filter(([, notes]) => notes.length > 0)
      .sort(([left], [right]) => left - right);
    if (channelNotes.length === 0) {
      continue;
    }

    const trackName = track.name || "";
    const split = channelNotes.length > 1;

    for (const [channel, rawNotes] of channelNotes) {
      const isDrums = channel === 9;
      const program = track.programs.get(channel) ?? 0;
      const info = instruments.get(`${channel}:${program}`);
      const family = isDrums
        ? "drums"
        : (info?.family ?? familyForProgram(program));

      const notes: ImporterNote[] = rawNotes
        .map((note) => {
          const time = ticksToSeconds(note.startTick);
          return {
            time,
            duration: Math.max(
              0,
              ticksToSeconds(note.startTick + note.durationTicks) - time,
            ),
            midi: note.midi,
            velocity: Math.max(1, Math.min(127, note.velocity)),
          };
        })
        .sort((left, right) => left.time - right.time || left.midi - right.midi);

      let duration = 0;
      for (const note of notes) {
        duration = Math.max(duration, note.time + note.duration);
      }

      voices.push({
        id: `${track.index}:${channel}`,
        trackIndex: track.index,
        channel,
        trackName,
        split,
        family,
        instrument: info?.name ?? family,
        program,
        isDrums,
        notes,
        duration,
        outOfRange: countOutOfRange(notes),
      });
    }
  }

  return voices;
}

/**
 * Turns MIDI bytes into the file model of the import page.
 *
 * `@tonejs/midi` reads the header (tempo, meter, tick conversion) and
 * instrument metadata. Note events are scanned from the raw MTrk chunks so
 * voice ids keep the file's original track index, including meta-only tracks.
 *
 * The model is language-neutral: display names and instrument badges are
 * assembled from the dictionaries in the view, so switching the language never
 * re-parses.
 */
export function parseImportFile(
  buffer: ArrayBuffer,
  fileName: string,
): ImportFileModel {
  const midi = new Midi(buffer);
  const raw = parseRawTracks(buffer);
  const tempo = readTempo(midi);
  const signature = readTimeSignature(midi);
  const voices = buildVoices(
    raw.tracks,
    midi,
    collectInstrumentInfo(midi),
  );

  let duration = midi.duration;
  for (const voice of voices) {
    duration = Math.max(duration, voice.duration);
  }

  return {
    fileName,
    bpm: tempo.bpm,
    timeSignature: signature.timeSignature,
    duration,
    voices,
    warnings: [...tempo.warnings, ...signature.warnings],
  };
}
