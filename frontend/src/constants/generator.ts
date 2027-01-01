// Hub-side constants around the generator: the library page size and the
// shared parameter label helpers. The form's own parameter domains live in
// `generator/constants.ts`.

export const LIBRARY_PAGE_SIZE = 12;

// The same label and duration helpers the generator form uses: the `strings`
// parameter is the lower bound of the melody, and the card shows the span the
// fret layout may use instead of a plain count.
export { formatDuration, stringsLabel } from "@/generator/constants";
