<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";

import { useAuthStore } from "@/stores/auth";

const { t } = useI18n();
const auth = useAuthStore();

const features = [
  { icon: "♪", key: "generator" },
  { icon: "♯", key: "trainer" },
  { icon: "↥", key: "import" },
] as const;
</script>

<template>
  <div class="page">
    <section class="home-hero">
      <h1 class="home-hero__title">{{ t("home.title") }}</h1>
      <p class="home-hero__lead">{{ t("home.about") }}</p>

      <div class="home-hero__actions">
        <template v-if="auth.isAuth">
          <RouterLink class="btn btn--primary" :to="{ name: 'generator' }">
            {{ t("home.toGenerator") }}
          </RouterLink>
          <RouterLink class="btn btn--secondary" :to="{ name: 'catalog' }">
            {{ t("home.toCatalog") }}
          </RouterLink>
          <RouterLink class="btn btn--ghost" :to="{ name: 'library' }">
            {{ t("home.toLibrary") }}
          </RouterLink>
        </template>
        <template v-else>
          <RouterLink class="btn btn--primary" :to="{ name: 'catalog' }">
            {{ t("home.toCatalog") }}
          </RouterLink>
          <RouterLink class="btn btn--secondary" :to="{ name: 'register' }">
            {{ t("home.createAccount") }}
          </RouterLink>
          <RouterLink class="btn btn--ghost" :to="{ name: 'login' }">
            {{ t("home.signIn") }}
          </RouterLink>
        </template>
      </div>
    </section>

    <section class="home-features" :aria-label="t('home.featuresTitle')">
      <article
        v-for="feature in features"
        :key="feature.key"
        class="feature card"
      >
        <span class="feature__icon" aria-hidden="true">{{ feature.icon }}</span>
        <h2 class="feature__title">
          {{ t(`home.features.${feature.key}.title`) }}
        </h2>
        <p class="feature__text">
          {{ t(`home.features.${feature.key}.text`) }}
        </p>
      </article>
    </section>

    <p class="home-note">{{ t("home.publicNote") }}</p>
  </div>
</template>
