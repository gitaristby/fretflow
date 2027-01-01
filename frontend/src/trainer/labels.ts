// Подписи грифа, которые нельзя записать статической строкой: номер струны,
// число ладов с русским счётом и описание ноты для `title`.
//
// Все слова приходят из локалей (`practice.*`), а модель остаётся без
// пользовательских строк: `createLabels` принимает `t` страницы, поэтому смена
// языка перерисовывает подписи без перезагрузки и без `?lang=`.

import { TUNING } from "./model/layout";
import type { Note } from "./model/score";

/** Минимум `t()` из vue-i18n: ключ, именованные значения и число для плюрала. */
export type Translate = (
  key: string,
  named?: Record<string, unknown>,
  plural?: number,
) => string;

/** English ordinal suffix: 1st, 2nd, 3rd, 11th, 22nd. */
export function ordinal(n: number): string {
  if (!Number.isFinite(n)) return "";
  const mod100 = n % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
  switch (n % 10) {
    case 1:
      return `${n}st`;
    case 2:
      return `${n}nd`;
    case 3:
      return `${n}rd`;
    default:
      return `${n}th`;
  }
}

/** Поля ноты, которых достаточно для подписи и описания. */
export type LabeledNote = Pick<Note, "name" | "fret"> &
  Partial<Pick<Note, "lane" | "finger" | "fallback">>;

export interface NoteLabels {
  /** «6-я струна» / «6th string». */
  stringLabel(n: number): string;
  /** «5 ладов» / «5 frets». */
  fretLabel(n: number): string;
  /** «указательный» / «index». */
  fingerName(finger: number): string;
  /** Чип ноты: лад или название ноты. */
  noteLabel(note: LabeledNote, mode: "fret" | "name"): string;
  /** `title` ноты: «E2 · 6-я струна · 2 лада · средний». */
  noteDescription(note: LabeledNote): string;
}

export function createLabels(t: Translate): NoteLabels {
  function stringLabel(n: number): string {
    return t("practice.string", { n, ordinal: ordinal(n) });
  }

  function fretLabel(n: number): string {
    return t("practice.frets", { n }, n);
  }

  function fingerName(finger: number): string {
    const key = `practice.finger.${finger}`;
    const name = t(key);
    // Неизвестный палец — пустая строка: описание просто останется без него.
    return name === key ? "" : name;
  }

  function noteLabel(note: LabeledNote, mode: "fret" | "name"): string {
    if (mode === "name") return note.name;
    if (note.fret === null || note.fret === undefined) return note.name;
    return String(note.fret);
  }

  function noteDescription(note: LabeledNote): string {
    if (note.fret === null || note.fret === undefined) {
      return t("practice.note.outOfRange", { name: note.name });
    }

    const tuning = TUNING[note.lane ?? -1];
    const description = t("practice.note.description", {
      name: note.name,
      string: tuning ? stringLabel(tuning.number) : "",
      fret: fretLabel(note.fret),
    });
    const finger = fingerName(note.finger ?? 0);

    return finger ? `${description} · ${finger}` : description;
  }

  return { stringLabel, fretLabel, fingerName, noteLabel, noteDescription };
}
