// Словари RU/EN: один и тот же набор ключей и никаких пустых строк.
//
// `strings.spec.ts` проверяет раскладку струн генератора, а полноту словарей
// до этой задачи не проверял никто. Задача 03 добавила много ключей
// `practice.*` (сцена, транспорт, такты, подсказки), поэтому пара проверок
// здесь дешевле, чем расхождение, которое заметит только пользователь.

import { describe, expect, it } from "vitest";

import en from "@/locales/en.json";
import ru from "@/locales/ru.json";

type Dictionary = { [key: string]: string | Dictionary };

/** Плоский список листовых ключей: `practice.bar.now`, `track.bpm`… */
function leaves(source: Dictionary, prefix = ""): string[] {
  const keys: string[] = [];

  for (const [key, value] of Object.entries(source)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") keys.push(path);
    else keys.push(...leaves(value, path));
  }

  return keys.sort();
}

function valueAt(source: Dictionary, path: string): string | undefined {
  let current: string | Dictionary | undefined = source;
  for (const part of path.split(".")) {
    if (typeof current !== "object" || current === null) return undefined;
    current = current[part];
  }
  return typeof current === "string" ? current : undefined;
}

describe("locales", () => {
  it("has the same key in both dictionaries", () => {
    expect(leaves(en as Dictionary)).toEqual(leaves(ru as Dictionary));
  });

  it("defines every key in both dictionaries", () => {
    for (const key of leaves(ru as Dictionary)) {
      expect(valueAt(ru as Dictionary, key), `ru.${key}`).toBeDefined();
      expect(valueAt(en as Dictionary, key), `en.${key}`).toBeDefined();
    }
  });

  it("keeps the practice strings non-empty", () => {
    // Some hub keys are deliberately empty (e.g. `admin.units.bank` fills a
    // unit shown by the view itself); the practice page has no such exception.
    for (const key of leaves(ru as Dictionary)) {
      if (!key.startsWith("practice.")) continue;
      expect(valueAt(ru as Dictionary, key), `ru.${key}`).toBeTruthy();
      expect(valueAt(en as Dictionary, key), `en.${key}`).toBeTruthy();
    }
  });

  it("keeps the practice strings of the native page", () => {
    const required = [
      "practice.stage.aria",
      "practice.bars.rulerAria",
      "practice.play.play",
      "practice.restart.aria",
      "practice.sound.mute",
      "practice.loop.buttonOff",
      "practice.ramp.head",
      "practice.labels.frets",
      "practice.melodyMute.label",
      "practice.note.description",
      "practice.finger.0",
      "practice.hint.play",
    ];

    for (const key of required) {
      expect(valueAt(ru as Dictionary, key), `ru.${key}`).toBeDefined();
      expect(valueAt(en as Dictionary, key), `en.${key}`).toBeDefined();
    }
  });

  it("names every accompaniment instrument in both languages", () => {
    const keys = [
      "piano",
      "steel_guitar",
      "nylon_guitar",
      "clean_guitar",
      "electric_piano",
      "finger_bass",
      "violin",
      "cello",
      "pizzicato",
      "strings",
      "flute",
      "clarinet",
      "tenor_sax",
      "trumpet",
    ];
    for (const key of keys) {
      expect(valueAt(ru as Dictionary, `instruments.${key}`), `ru.${key}`).toBeTruthy();
      expect(valueAt(en as Dictionary, `instruments.${key}`), `en.${key}`).toBeTruthy();
    }
  });

  it("pluralizes fret counts for both languages", () => {
    // RU: three forms (1 лад / 2 лада / 5 ладов), EN: two (fret / frets).
    expect(valueAt(ru as Dictionary, "practice.frets")?.split("|")).toHaveLength(3);
    expect(valueAt(en as Dictionary, "practice.frets")?.split("|")).toHaveLength(2);
  });
});
