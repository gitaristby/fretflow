<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { errorMessage } from "@/api/errorMessage";
import PlayerMini from "@/components/PlayerMini.vue";
import { useAuthStore } from "@/stores/auth";
import { useTracksStore } from "@/stores/tracks";
import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const tracks = useTracksStore();
const ui = useUiStore();

const initial = computed(() =>
  (auth.user?.username ?? "?").slice(0, 1).toUpperCase(),
);

// The panel has no stable path: the link is the address the API handed to this
// admin for this process, so it is never guessed and never cached in a build.
const adminPath = computed(() => auth.user?.admin_path ?? null);

// `--topbar-h` is a nominal 56 px token, but below 992 px the header wraps the
// navigation onto a second row and grows to ~112 px. The compact transport's
// sheet and the toasts hang below the real header, so its measured height is
// published as `--topbar-real-h`.
const bar = ref<HTMLElement | null>(null);
let observer: ResizeObserver | null = null;

function publishHeight(): void {
  const height = bar.value?.offsetHeight ?? 0;
  document.documentElement.style.setProperty(
    "--topbar-real-h",
    height > 0 ? `${height}px` : "var(--topbar-h)",
  );
}

onMounted(() => {
  if (!bar.value) return;
  observer = new ResizeObserver(publishHeight);
  observer.observe(bar.value);
  publishHeight();
});

onBeforeUnmount(() => {
  observer?.disconnect();
  observer = null;
  document.documentElement.style.removeProperty("--topbar-real-h");
});

// One source for the active nav item: pages declare their section in the
// route meta, so `/import/:id` and `/upload` light the same link.
const activeSection = computed(() => route.meta.nav ?? null);

const items = computed(() => {
  const list: { name: string; label: string; section: string }[] = [];
  if (auth.isAuth) {
    list.push({
      name: "generator",
      label: t("nav.generator"),
      section: "generator",
    });
  }
  list.push({ name: "catalog", label: t("nav.catalog"), section: "catalog" });
  if (auth.isAuth) {
    list.push({
      name: "library",
      label: t("nav.library"),
      section: "library",
    });
    list.push({ name: "upload", label: t("nav.import"), section: "import" });
  }
  return list;
});

// A nav link that points at the page already on screen would be a no-op
// navigation. Instead of swallowing the click, the page is asked to start
// over: the generator rolls a new form, the catalog re-rolls its random
// sample. The capture phase runs before the link's own handler, so
// `preventDefault` cancels the duplicate navigation; modified clicks (new tab,
// new window) stay with the browser.
function onNavClick(event: MouseEvent, item: { name: string }): void {
  if (
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return;
  }
  if (router.resolve({ name: item.name }).fullPath !== route.fullPath) return;
  event.preventDefault();
  ui.requestRefresh();
}

const nextLocaleName = computed(() =>
  ui.locale === "ru" ? t("lang.en") : t("lang.ru"),
);

function switchLocale(): void {
  ui.toggleLocale();
}

async function signOut(): Promise<void> {
  try {
    await auth.logout();
    tracks.reset();
    ui.toast(t("toast.loggedOut"));
    await router.push({ name: "login" });
  } catch (error) {
    ui.toast(errorMessage(error), "error");
  }
}
</script>

<template>
  <header ref="bar" class="topbar">
    <div class="topbar__inner">
      <RouterLink class="brand" to="/" :aria-label="t('aria.home')">
        <span class="brand__mark" aria-hidden="true">♪</span>
        <span>{{ t("app.name") }}</span>
        <span class="brand__tag">{{ t("app.tagline") }}</span>
      </RouterLink>

      <div class="topbar__nav">
        <nav class="nav" :aria-label="t('aria.mainNav')">
          <RouterLink
            v-for="item in items"
            :key="item.section"
            class="nav__link"
            :class="{
              'nav__link--active': activeSection === item.section,
            }"
            :to="{ name: item.name }"
            :aria-current="activeSection === item.section ? 'page' : undefined"
            @click.capture="onNavClick($event, item)"
          >
            {{ item.label }}
          </RouterLink>
        </nav>

        <PlayerMini />
      </div>

      <div class="topbar__actions">
        <button
          class="icon-btn icon-btn--bordered"
          type="button"
          :aria-label="t('aria.switchLanguageTo', { language: nextLocaleName })"
          :title="t('aria.switchLanguageTo', { language: nextLocaleName })"
          @click="switchLocale"
        >
          {{ ui.locale === "ru" ? "EN" : "RU" }}
        </button>

        <template v-if="auth.isAuth">
          <RouterLink
            class="profile-link"
            :to="{
              name: 'profile',
              params: { username: auth.user?.username },
            }"
            :aria-label="t('aria.userProfile', { username: auth.user?.username })"
            :title="t('profile.title')"
          >
            <span class="avatar" aria-hidden="true">{{ initial }}</span>
            <span class="username">{{ auth.user?.username }}</span>
          </RouterLink>
          <RouterLink
            v-if="adminPath"
            class="btn btn--ghost btn--small"
            :to="adminPath"
            :aria-label="t('aria.adminPanel')"
            :title="t('admin.title')"
          >
            {{ t("admin.link") }}
          </RouterLink>
          <button
            class="btn btn--ghost btn--small"
            type="button"
            :aria-label="t('auth.logout')"
            @click="signOut"
          >
            {{ t("auth.logout") }}
          </button>
        </template>
        <template v-else>
          <RouterLink class="btn btn--ghost btn--small" :to="{ name: 'login' }">
            {{ t("home.signIn") }}
          </RouterLink>
          <RouterLink
            class="btn btn--primary btn--small topbar__register"
            :to="{ name: 'register' }"
          >
            {{ t("home.createAccount") }}
          </RouterLink>
        </template>
      </div>
    </div>
  </header>
</template>
