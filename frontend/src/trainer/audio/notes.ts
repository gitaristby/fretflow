// The flat note list the sound engine plays.
//
// The whole file is mixed,
// the guitar part is the one on screen and every other track is the backing
// band. Every note keeps its track index, so the "quieter melody" level can
// follow the track the user is looking at without rebuilding the list on every
// switch.
//
// Differences from the package: the song comes in as an argument instead of the
// global `state`, and the list is returned instead of being pushed into the
// engine. The signature check of the package (`state.audioSignature`) is left
// to the caller: this module is pure.

import type { Song } from "../model/score";

/**
 * One note ready for the synth: its own channel and program, so several tracks
 * (guitar, piano, drums) sound at once.
 *
 * `_scheduled` and `_scheduledOff` are bookkeeping of the scheduler: it writes
 * them, nothing else reads them.
 */
export interface AudioNote {
  time: number;
  duration: number;
  midi: number;
  velocity: number;
  isDrum: boolean;
  trackIndex: number;
  family: string;
  channel: number;
  program: number;
  _scheduled?: boolean;
  _scheduledOff?: boolean;
}

/** General MIDI percussion channel; drums never share a melodic channel. */
const DRUM_CHANNEL = 9;
const LAST_CHANNEL = 15;

/** Tracks with notes, in file order: an empty part makes no sound. */
function playableTracks(song: Song): Song["tracks"] {
  return song.tracks.filter((track) => track.notes.length);
}

/**
 * Channels 0…8 and 10…15 are handed out per track; the percussion channel is
 * skipped, and a file with more than 15 melodic parts reuses channel 0.
 */
function allocateChannel(track: Song["tracks"][number], next: number): number {
  if (track.isDrums) return DRUM_CHANNEL;

  let channel = next;
  while (channel === DRUM_CHANNEL) channel += 1;
  if (channel > LAST_CHANNEL) channel = 0;
  return channel;
}

/** Same order as the package: by start, then the higher pitch first. */
function byTime(a: AudioNote, b: AudioNote): number {
  return a.time - b.time || b.midi - a.midi;
}

/** Flattens the tracks of `song` into the note list of the audio engine. */
export function buildAudioNotes(song: Song): AudioNote[] {
  const notes: AudioNote[] = [];
  let nextChannel = 0;

  for (const track of playableTracks(song)) {
    const channel = allocateChannel(track, nextChannel);
    if (!track.isDrums) nextChannel = channel + 1;

    for (const note of track.notes) {
      notes.push({
        time: note.time,
        duration: note.duration,
        midi: note.midi,
        velocity: note.velocity,
        isDrum: track.isDrums,
        trackIndex: track.index,
        family: track.family,
        channel,
        program: track.program ?? 0,
      });
    }
  }

  notes.sort(byTime);
  return notes;
}
