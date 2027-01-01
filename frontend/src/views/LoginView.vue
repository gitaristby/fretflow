<script setup lang="ts">
import { reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { errorCode, errorMessage } from "@/api/errorMessage";
import { useAuthStore } from "@/stores/auth";
import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const ui = useUiStore();

const login = ref("");
const password = ref("");
const fieldErrors = reactive({ login: "", password: "" });
const banner = ref<string | null>(null);
const busy = ref(false);

function validate(): boolean {
  fieldErrors.login = "";
  fieldErrors.password = "";
  if (!login.value.trim()) {
    fieldErrors.login = t("validation.required");
  }
  if (!password.value) {
    fieldErrors.password = t("validation.required");
  }
  return !fieldErrors.login && !fieldErrors.password;
}

async function submit(): Promise<void> {
  banner.value = null;
  if (!validate()) return;

  busy.value = true;
  try {
    await auth.login({ login: login.value.trim(), password: password.value });
    ui.toast(t("toast.loggedIn"));
    const redirect =
      typeof route.query.redirect === "string"
        ? route.query.redirect
        : "/generator";
    await router.replace(redirect);
  } catch (caught) {
    banner.value =
      errorCode(caught) === "validation_error"
        ? t("errors.validation_error")
        : errorMessage(caught);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="auth">
    <section class="card auth__card">
      <header class="auth__head">
        <h1 class="auth__title">{{ t("auth.login.title") }}</h1>
        <p class="page-head__subtitle">{{ t("auth.login.subtitle") }}</p>
      </header>

      <form class="form" novalidate @submit.prevent="submit">
        <div class="field">
          <label class="field__label" for="login-identifier">
            {{ t("auth.fields.login") }}
          </label>
          <input
            id="login-identifier"
            v-model="login"
            class="input"
            type="text"
            autocomplete="username"
            autocapitalize="none"
            spellcheck="false"
            :aria-invalid="Boolean(fieldErrors.login)"
            :aria-describedby="fieldErrors.login ? 'login-identifier-error' : undefined"
          />
          <p
            v-if="fieldErrors.login"
            id="login-identifier-error"
            class="field__error"
          >
            {{ fieldErrors.login }}
          </p>
        </div>

        <div class="field">
          <label class="field__label" for="login-password">
            {{ t("auth.fields.password") }}
          </label>
          <input
            id="login-password"
            v-model="password"
            class="input"
            type="password"
            autocomplete="current-password"
            :aria-invalid="Boolean(fieldErrors.password)"
            :aria-describedby="fieldErrors.password ? 'login-password-error' : undefined"
          />
          <p
            v-if="fieldErrors.password"
            id="login-password-error"
            class="field__error"
          >
            {{ fieldErrors.password }}
          </p>
        </div>

        <div v-if="banner" class="banner banner--error" role="alert">
          <span class="banner__icon" aria-hidden="true">!</span>
          <span class="banner__body">
            <span class="banner__text">{{ banner }}</span>
          </span>
        </div>

        <button
          class="btn btn--primary btn--block"
          type="submit"
          :disabled="busy"
          :aria-busy="busy"
        >
          {{ busy ? t("common.loading") : t("auth.login.submit") }}
        </button>
      </form>

      <p class="auth__switch">
        <span>{{ t("auth.login.noAccount") }}</span>
        <RouterLink :to="{ name: 'register' }">
          {{ t("auth.login.toRegister") }}
        </RouterLink>
      </p>
      <p class="auth__switch">
        <RouterLink :to="{ name: 'catalog' }">
          {{ t("auth.backToCatalog") }}
        </RouterLink>
      </p>
    </section>
  </div>
</template>
