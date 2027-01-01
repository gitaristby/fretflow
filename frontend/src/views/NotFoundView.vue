<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";

const { t } = useI18n();
</script>

<template>
  <div class="page not-found">
    <span class="not-found__code" aria-hidden="true">404</span>
    <h1 class="page-head__title">{{ t("notFound.title") }}</h1>
    <p class="page-head__subtitle">{{ t("notFound.subtitle") }}</p>
    <div class="row">
      <RouterLink class="btn btn--primary" :to="{ name: 'home' }">
        {{ t("notFound.back") }}
      </RouterLink>
      <RouterLink class="btn btn--secondary" :to="{ name: 'catalog' }">
        {{ t("home.toCatalog") }}
      </RouterLink>
    </div>
  </div>
</template>
