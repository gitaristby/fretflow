import { i18n } from "@/locales";

import { ApiError } from "./client";

/** Label of a field the backend pointed at in a `validation_error` detail. */
const FIELD_LABELS: Record<string, string> = {
  // Generator parameters: the form names the field it submits, and the
  // error text spells that field out when the backend rejects it.
  bpm: "track.bpm",
  key: "track.key",
  mode: "track.mode",
  bars: "track.bars",
  form: "track.form",
  strings: "track.strings",
  outro: "track.outro",
  borrowed: "track.borrowed",
  n16: "track.n16",
  seed: "track.seed",
  title: "track.renameLabel",
  username: "auth.fields.username",
  email: "auth.fields.email",
  password: "auth.fields.password",
  login: "auth.fields.login",
};

/** Translate a key, or return an empty string when the dictionary lacks it. */
function translate(key: string): string {
  const text = i18n.global.t(key);
  return text === key ? "" : text;
}

/** Localized name of the rejected field, empty when we have no label for it. */
function fieldLabel(error: unknown): string {
  if (!(error instanceof ApiError) || !Array.isArray(error.details)) return "";
  const field = error.details[0]?.field;
  if (!field) return "";
  // Panel settings bring their own label table (`admin.fields.<key>`), so a
  // rejected key needs no entry here.
  return translate(FIELD_LABELS[field] ?? `admin.fields.${field}`);
}

/** Translate an API failure into a user-facing string. */
export function errorMessage(error: unknown): string {
  const code = error instanceof ApiError ? error.code : "generic";
  const translated = translate(`errors.${code}`);
  if (!translated) return i18n.global.t("errors.generic");
  if (code !== "validation_error") return translated;

  // A validation failure names the offending field; the generic text alone
  // gives the user nothing to fix.
  const field = fieldLabel(error);
  return field
    ? i18n.global.t("errors.validationField", { field })
    : translated;
}

export function errorCode(error: unknown): string {
  return error instanceof ApiError ? error.code : "generic";
}
