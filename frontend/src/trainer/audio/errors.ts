// Errors of the practice audio engine.
//
// The engine never builds a user-facing sentence: every failure carries a code
// and the page maps it to a locale key. The shape repeats `PlayerError` of
// `audio/midiPlayer.ts`, so the catalog and the practice screen report audio
// failures the same way.
//
// `audio_unsupported` — the browser has no AudioContext;
// `audio_worklet`     — the worklet module cannot be registered;
// `bank_failed`       — the SoundFont is missing, unfetchable or unusable.

export type PracticeAudioErrorCode =
  | "audio_unsupported"
  | "audio_worklet"
  | "bank_failed";

export class PracticeAudioError extends Error {
  readonly code: PracticeAudioErrorCode;

  constructor(code: PracticeAudioErrorCode) {
    super(code);
    this.name = "PracticeAudioError";
    this.code = code;
  }
}
