import { onBeforeUnmount, onMounted, ref, type Ref } from "vue";

/**
 * Reactive `matchMedia`: `true` while the query matches.
 *
 * A few layouts (the compact transport, see `PLAYER_COMPACT_QUERY`) need the
 * answer in the template, not only in CSS: rendering both variants and hiding
 * one with `display: none` would duplicate the player's buttons and sliders in
 * the accessibility tree. Rotating the device flips the value through the
 * `change` listener, so the component re-renders in the other layout.
 */
export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false);
  let list: MediaQueryList | null = null;

  function onChange(event: MediaQueryListEvent): void {
    matches.value = event.matches;
  }

  onMounted(() => {
    list = window.matchMedia(query);
    matches.value = list.matches;
    list.addEventListener("change", onChange);
  });

  onBeforeUnmount(() => {
    list?.removeEventListener("change", onChange);
    list = null;
  });

  return matches;
}