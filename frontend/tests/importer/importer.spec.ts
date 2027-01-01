// Importer model, selection and playback plan of the native import page.
//
// The fixture is the old standalone demo file: a tempo track, a guitar lead
// with one out-of-range note, drums and a split keyboard track.

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { formatDuration, formatNumber } from "@/importer/format";
import { parseImportFile } from "@/importer/midi";
import { buildPlaybackPlan, PreviewAudio } from "@/importer/preview";
import {
  changeInclude,
  createDefaultSelection,
  getSelectionError,
  normalizeSelection,
  selectDisplay,
} from "@/importer/selection";

function fixtureBuffer(): ArrayBuffer {
  // `new URL(…, import.meta.url)` cannot be used here: the happy-dom
  // environment replaces the global constructor.
  const path = join(dirname(fileURLToPath(import.meta.url)), "../fixtures/importer-demo.mid");
  const bytes = readFileSync(path);
  return bytes.buffer.slice(
    bytes.byteOffset,
    bytes.byteOffset + bytes.byteLength,
  ) as ArrayBuffer;
}

const model = parseImportFile(fixtureBuffer(), "demo.mid");
const voiceIds = model.voices.map((voice) => voice.id);
const totalNotes = model.voices.reduce(
  (sum, voice) => sum + voice.notes.length,
  0,
);

describe("parseImportFile", () => {
  it("parses the demo into voices with stable ids", () => {
    expect(model.bpm).toBe(120);
    expect(model.timeSignature).toBe("4/4");
    expect(model.duration).toBeGreaterThan(3.9);
    expect(model.duration).toBeLessThan(4.1);
    expect(model.warnings).toEqual([]);
    expect(voiceIds).toEqual(["1:0", "2:1", "3:9", "4:2", "4:3"]);
    expect(model.voices[0].trackName).toBe("Lead Guitar");
    expect(model.voices[0].split).toBe(false);
    expect(model.voices[0].family).toBe("guitar");
    expect(model.voices[0].channel).toBe(0);
    expect(model.voices[0].outOfRange).toBe(1);
    expect(model.voices[2].isDrums).toBe(true);
    expect(model.voices[2].family).toBe("drums");
    expect(model.voices[3].split).toBe(true);
    expect(model.voices[3].channel).toBe(2);
    expect(model.voices[4].channel).toBe(3);
    expect(model.voices[3].program).toBe(0);
    expect(model.voices[4].program).toBe(48);
  });
});

describe("selection", () => {
  it("includes every voice and picks a melodic display by default", () => {
    const selection = createDefaultSelection(model.voices);
    expect(selection.include).toEqual(voiceIds);
    expect(selection.display).toBe("1:0");
    expect(getSelectionError(model.voices, selection)).toBeNull();
  });

  it("rejects empty, drum-only and bad display snapshots", () => {
    expect(
      getSelectionError(model.voices, { include: [], display: null }),
    ).toBe("empty");
    expect(
      getSelectionError(model.voices, { include: ["3:9"], display: "1:0" }),
    ).toBe("noMelodic");
    expect(
      getSelectionError(model.voices, { include: ["1:0"], display: "3:9" }),
    ).toBe("displayNotIncluded");
    expect(
      getSelectionError(model.voices, {
        include: ["1:0", "3:9"],
        display: "3:9",
      }),
    ).toBe("displayDrums");
    expect(
      getSelectionError(model.voices, { include: ["1:0"], display: "4:2" }),
    ).toBe("displayNotIncluded");
    expect(
      getSelectionError(model.voices, {
        include: ["1:0", "4:2"],
        display: "missing",
      }),
    ).toBe("displayNotIncluded");
  });

  it("keeps a usable fretboard voice after user actions", () => {
    let selection = createDefaultSelection(model.voices);
    selection = changeInclude(model.voices, selection, "1:0", false);
    expect(selection.include).not.toContain("1:0");
    expect(selection.display).toBe("2:1");

    selection = selectDisplay(model.voices, selection, "4:2");
    expect(selection.display).toBe("4:2");

    selection = selectDisplay(model.voices, selection, "3:9");
    expect(selection.display).toBe("4:2");

    const drumOnly = { include: ["3:9"], display: "4:2" };
    expect(getSelectionError(model.voices, drumOnly)).toBe("noMelodic");
  });

  it("normalizes snapshots from untrusted input", () => {
    const unknown = normalizeSelection(model.voices, {
      include: ["bad", "4:2", "4:2"],
      display: "bad",
    });
    expect(unknown.include).toEqual(["4:2"]);
    expect(unknown.display).toBe("4:2");

    const empty = normalizeSelection(model.voices, {
      include: [],
      display: null,
    });
    expect(empty.include).toEqual(voiceIds);
    expect(empty.display).toBe("1:0");

    const drumsDisplay = normalizeSelection(model.voices, {
      include: voiceIds,
      display: "3:9",
    });
    expect(drumsDisplay.display).toBe("1:0");

    const displayOutsideInclude = normalizeSelection(model.voices, {
      include: ["2:1", "3:9"],
      display: "1:0",
    });
    expect(displayOutsideInclude.include).toEqual(["2:1", "3:9"]);
    expect(displayOutsideInclude.display).toBe("2:1");

    const drumVoices = [{ id: "0:9", isDrums: true, notes: [{ midi: 36 }] }];
    const onlyDrums = normalizeSelection(drumVoices, {
      include: [],
      display: null,
    });
    expect(onlyDrums.include).toEqual(["0:9"]);
    expect(onlyDrums.display).toBeNull();
    expect(getSelectionError(drumVoices, onlyDrums)).toBe("noMelodic");
  });
});

describe("preview playback plan", () => {
  it("assigns drums to channel 9 and schedules every note in order", () => {
    const plan = buildPlaybackPlan(model.voices);
    expect(plan.channelPlans).toHaveLength(model.voices.length);
    expect(plan.events).toHaveLength(totalNotes * 2);
    expect(plan.events[0].type).toBe("on");

    const drumPlan = plan.channelPlans.find((item) => item.voiceId === "3:9");
    expect(drumPlan?.channel).toBe(9);

    const melodicChannels = plan.channelPlans
      .filter((item) => !item.isDrums)
      .map((item) => item.channel);
    expect(new Set(melodicChannels).size).toBe(melodicChannels.length);
    expect(melodicChannels).not.toContain(9);

    for (let index = 1; index < plan.events.length; index += 1) {
      expect(plan.events[index - 1].time).toBeLessThanOrEqual(
        plan.events[index].time,
      );
    }
    expect(plan.duration).toBeGreaterThan(3.9);
    expect(plan.duration).toBeLessThan(4.1);
  });

  it("reports unavailable audio without a bank", () => {
    const preview = new PreviewAudio({ sfUrl: "" });
    expect(preview.canAttempt()).toBe(false);
  });
});

describe("formatting", () => {
  it("rounds numbers and formats durations as m:ss", () => {
    expect(formatNumber(120)).toBe("120");
    expect(formatNumber(119.96)).toBe("120");
    expect(formatNumber(119.94)).toBe("119.9");
    expect(formatDuration(0)).toBe("0:00");
    expect(formatDuration(65.4)).toBe("1:05");
  });
});
