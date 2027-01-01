// Typed DOM subscriptions for the practice page: a component registers its
// listeners in one place and gets a single disposer back, so a listener can
// never outlive the view that added it.

type EventMapFor<T extends EventTarget> = T extends Window
  ? WindowEventMap
  : T extends Document
    ? DocumentEventMap
    : T extends HTMLElement
      ? HTMLElementEventMap
      : Record<string, Event>;

export type Listen = <
  T extends EventTarget,
  K extends keyof EventMapFor<T>,
>(
  target: T | null | undefined,
  type: K,
  listener: (event: EventMapFor<T>[K]) => void,
  options?: boolean | AddEventListenerOptions,
) => () => void;

/**
 * Install a group of listeners; the returned function removes all of them.
 * `on(null, …)` is a no-op so a missing template ref needs no guard.
 */
export function bindListeners(install: (on: Listen) => void): () => void {
  const disposers: Array<() => void> = [];

  function on<T extends EventTarget, K extends keyof EventMapFor<T>>(
    target: T | null | undefined,
    type: K,
    listener: (event: EventMapFor<T>[K]) => void,
    options?: boolean | AddEventListenerOptions,
  ): () => void {
    if (!target) return () => undefined;

    const eventName = String(type);
    const handler = listener as EventListener;
    target.addEventListener(eventName, handler, options);

    let active = true;
    const off = (): void => {
      if (!active) return;
      active = false;
      target.removeEventListener(eventName, handler, options);
      const index = disposers.indexOf(off);
      if (index >= 0) disposers.splice(index, 1);
    };

    disposers.push(off);
    return off;
  }

  install(on);

  return () => {
    for (const off of disposers.splice(0)) off();
  };
}
