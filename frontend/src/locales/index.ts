import { createI18n } from "vue-i18n";

import en from "./en.json";
import ru from "./ru.json";

export const SUPPORTED_LOCALES = ["ru", "en"] as const;
export type Locale = (typeof SUPPORTED_LOCALES)[number];

const STORAGE_KEY = "fretflow.locale";
const DEFAULT_LOCALE: Locale = "ru";

function isLocale(value: string | null): value is Locale {
  return value !== null && (SUPPORTED_LOCALES as readonly string[]).includes(value);
}

function initialLocale(): Locale {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (isLocale(stored)) return stored;
  } catch {
    // private mode / storage disabled: fall back to the default
  }
  return DEFAULT_LOCALE;
}

// Русский счёт: три формы («1 лад», «2 лада», «5 ладов»). Без правила
// vue-i18n выбирает только две формы (английская логика), поэтому строки с `|`
// в `ru.json` («practice.frets») читались бы как «2 ладов». Английский
// оставлен на встроенном правиле (one/other).
const PLURAL_RULES = {
  ru(choice: number): number {
    const mod10 = choice % 10;
    const mod100 = choice % 100;
    if (mod10 === 1 && mod100 !== 11) return 0;
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 1;
    return 2;
  },
};

export const i18n = createI18n({
  legacy: false,
  locale: initialLocale(),
  fallbackLocale: "en",
  messages: { ru, en },
  pluralizationRules: PLURAL_RULES,
});

export function currentLocale(): Locale {
  return i18n.global.locale.value as Locale;
}

export function setLocale(locale: Locale): void {
  i18n.global.locale.value = locale;
  document.documentElement.setAttribute("lang", locale);
  try {
    localStorage.setItem(STORAGE_KEY, locale);
  } catch {
    // ignore: the choice just will not persist
  }
}

if (typeof document !== "undefined") {
  document.documentElement.setAttribute("lang", currentLocale());
}
