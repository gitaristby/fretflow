import { defineStore } from "pinia";
import { ref } from "vue";

import { currentLocale, setLocale, type Locale } from "@/locales";

export type ToastKind = "success" | "error";

export interface Toast {
  id: number;
  message: string;
  kind: ToastKind;
}

const TOAST_TTL_MS = 3500;

export const useUiStore = defineStore("ui", () => {
  const locale = ref<Locale>(currentLocale());
  const toasts = ref<Toast[]>([]);
  // Bumped when the user asks for the page that is already on screen: the
  // shell remounts the view, so a page starts over instead of ignoring a nav
  // click that would otherwise be a no-op navigation.
  const refreshToken = ref(0);
  let nextId = 0;
  const timers = new Map<number, number>();

  function dismiss(id: number): void {
    const timer = timers.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timers.delete(id);
    }
    toasts.value = toasts.value.filter((toast) => toast.id !== id);
  }

  function toast(message: string, kind: ToastKind = "success"): void {
    const id = ++nextId;
    toasts.value.push({ id, message, kind });
    timers.set(id, window.setTimeout(() => dismiss(id), TOAST_TTL_MS));
  }

  function changeLocale(next: Locale): void {
    setLocale(next);
    locale.value = next;
  }

  function toggleLocale(): void {
    changeLocale(locale.value === "ru" ? "en" : "ru");
  }

  function requestRefresh(): void {
    refreshToken.value += 1;
  }

  return {
    locale,
    toasts,
    refreshToken,
    toast,
    dismiss,
    changeLocale,
    toggleLocale,
    requestRefresh,
  };
});
