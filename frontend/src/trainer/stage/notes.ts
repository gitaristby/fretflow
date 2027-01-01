// Чипы нот сцены: создание узлов и обновление их подписей.
//
// Без мутации модели: те же классы
// (`.note`, `.note-chip`, `finger-N`, `is-fallback`) и то же правило «чип
// тянется до следующей ноты своей струны», но ссылки на узлы хранит
// `NoteView`, а не сама нота.

import type { NoteLabels } from "../labels";
import { STRINGS } from "../model/layout";
import type { Note, Track } from "../model/score";

/** Один чип ноты: сама нота, её узлы и ближайшая нота той же струны. */
export interface NoteView {
  note: Note;
  el: HTMLElement;
  labelEl: HTMLElement;
  /** Время следующей ноты этой же струны; `Infinity` — больше нет. */
  nextLaneTime: number;
}

export type LabelMode = "fret" | "name";

/**
 * Нарисовать ноты дорожки заново и вернуть их представления.
 *
 * Слой очищается целиком: смена трека приходит сюда же, а держать соответствие
 * «старый узел → новая нота» значило бы повторять ошибки прошлой отрисовки.
 */
export function createNoteViews(
  layer: HTMLElement,
  track: Track,
  labels: NoteLabels,
  labelMode: LabelMode,
): NoteView[] {
  const fragment = document.createDocumentFragment();
  const views: NoteView[] = [];

  for (const note of track.notes) {
    const node = document.createElement("div");
    node.className = "note";
    node.classList.add(`finger-${note.finger ?? 0}`);
    if (note.fallback) node.classList.add("is-fallback");
    if (labelMode === "name" || note.fallback) node.classList.add("note-name-mode");

    const chip = document.createElement("div");
    chip.className = "note-chip";

    const label = document.createElement("span");
    label.className = "note-label";
    label.textContent = labels.noteLabel(note, labelMode);
    chip.append(label);

    node.append(chip);
    node.title = labels.noteDescription(note);
    fragment.append(node);

    views.push({ note, el: node, labelEl: label, nextLaneTime: Infinity });
  }

  layer.replaceChildren(fragment);

  // Drawing a note up to the next onset of its own string keeps a small gap
  // even when the source MIDI sustains two notes without a real rest.
  const laneNext = new Array<number>(STRINGS).fill(Infinity);
  for (let i = views.length - 1; i >= 0; i -= 1) {
    const view = views[i];
    const lane = view.note.lane ?? -1;
    const onNeck = lane >= 0 && lane < STRINGS;
    view.nextLaneTime = onNeck ? laneNext[lane] : Infinity;
    if (onNeck) laneNext[lane] = view.note.time;
  }

  return views;
}

/** Переписать подписи и `title` после смены языка или режима подписей. */
export function refreshNoteLabels(
  views: NoteView[],
  labels: NoteLabels,
  mode: LabelMode,
): void {
  for (const view of views) {
    view.labelEl.textContent = labels.noteLabel(view.note, mode);
    view.el.title = labels.noteDescription(view.note);
    view.el.classList.toggle(
      "note-name-mode",
      mode === "name" || Boolean(view.note.fallback),
    );
  }
}
