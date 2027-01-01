// Parameter labels shared by the track card, the library and the catalog.
//
// Generator codes are used as locale keys, but vue-i18n reads `.`, `[` and `'`
// in a key as path syntax: `params.form.aaba'` never resolves and the card
// shows the raw key. Values are encoded before the lookup instead of being
// pasted into the path, and a missing key falls back to the code itself rather
// than to `params.…`.

type Translate = (key: string) => string;
type HasMessage = (key: string) => boolean;

/**
 * Encode the characters that are special in an i18n key path.
 *
 * A value ending in an encoded character keeps its trailing `_` stripped, so a
 * locale key stays a readable identifier: `aaba'` is looked up as
 * `params.form.aaba_prime` (see `locales/*.json`). No generator code contains
 * `.` or brackets today; they are encoded anyway, because a future value that
 * did would silently fall back to the raw code.
 */
export function paramPart(value: string): string {
  return value
    .replace(/'/g, "_prime_")
    .replace(/\./g, "_dot_")
    .replace(/\[/g, "_bracket_")
    .replace(/\]/g, "_closing_bracket_")
    .replace(/_+$/, "");
}

/**
 * Localized label of one generator parameter value.
 *
 * `group` is a `params.*` section (`form`, `mode`, `borrowed`, …), `value` is the
 * code the generator stores. Unknown codes stay visible as-is so a newer
 * generator value does not turn into a broken translation key.
 */
export function paramLabel(
  t: Translate,
  te: HasMessage,
  group: string,
  value: string,
): string {
  const key = `params.${group}.${paramPart(value)}`;
  return te(key) ? t(key) : value;
}
