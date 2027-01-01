// Горячие клавиши страницы практики.
//
// `Space`, `←`/`→`, `R`, `L`, `M`, `G`, `T`. Правила:
// - удержание клавиши повторяет действие, поэтому `event.repeat` отбрасывается;
// - в полях ввода (input/select/textarea, кнопки и contenteditable) шорткаты не
//   работают, иначе `Space` заново нажимал бы кнопку под фокусом;
// - ячейка такта — исключение: после клика она держит фокус, но `Space` там
//   значит play/pause, а не повторный выбор такта.
//
// Слушатель вешается на `window` страницы: iframe больше нет, поэтому отдавать
// фокус некому. Escape сюда не входит: панели закрывает тот компонент, который
// их открыл (у страницы нет их состояния).

import { bindListeners } from "./dom";

export interface PracticeKeyHandlers {
  togglePlay: () => void;
  seekByBar: (direction: number) => void;
  restart: () => void;
  toggleMute: () => void;
  toggleMelodyMute: () => void;
  toggleLoop: () => void;
  toggleRamp: () => void;
}

/** Находится ли фокус в поле ввода, где шорткаты не должны срабатывать. */
export function inFormField(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  const tag = element?.tagName?.toUpperCase?.() ?? "";
  // Bar cells keep the focus after a click, but Space there must play/pause.
  const isBarCell = Boolean(element?.closest?.(".bar-cell"));
  // The chord popover owns its own arrows and Escape handling.
  const inPopover = Boolean(element?.closest?.(".chord-popover"));

  return (
    tag === "INPUT" ||
    tag === "SELECT" ||
    tag === "TEXTAREA" ||
    (tag === "BUTTON" && !isBarCell) ||
    inPopover ||
    Boolean(element?.isContentEditable)
  );
}

/** Подписаться на клавиатуру страницы; возвращает функцию отписки. */
export function setupPracticeKeyboard(
  handlers: PracticeKeyHandlers,
): () => void {
  function onKeyDown(event: KeyboardEvent): void {
    // Holding a key must not repeat a toggle (Space would flicker play/pause,
    // L would blink the repeat). Held arrows step too, but a jumpy bar walk is
    // worse than none, so every shortcut is one press.
    if (event.repeat) return;
    if (inFormField(event.target)) return;

    switch (event.code) {
      case "Space":
        event.preventDefault();
        handlers.togglePlay();
        return;
      case "ArrowLeft":
        event.preventDefault();
        handlers.seekByBar(-1);
        return;
      case "ArrowRight":
        event.preventDefault();
        handlers.seekByBar(1);
        return;
      case "KeyR":
        event.preventDefault();
        handlers.restart();
        return;
      case "KeyM":
        event.preventDefault();
        handlers.toggleMute();
        return;
      case "KeyG":
        event.preventDefault();
        handlers.toggleMelodyMute();
        return;
      case "KeyL":
        event.preventDefault();
        handlers.toggleLoop();
        return;
      case "KeyT":
        event.preventDefault();
        handlers.toggleRamp();
        return;
      default:
    }
  }

  return bindListeners((on) => on(window, "keydown", onKeyDown));
}
