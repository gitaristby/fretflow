<script setup lang="ts">
import { reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";

import { errorCode, errorMessage } from "@/api/errorMessage";
import { useAuthStore } from "@/stores/auth";
import { useUiStore } from "@/stores/ui";
import {
  PASSWORD_MIN,
  USERNAME_RE,
  isValidEmail,
} from "@/utils/validation";

const { t } = useI18n();
const router = useRouter();
const auth = useAuthStore();
const ui = useUiStore();

const username = ref("");
const email = ref("");
const password = ref("");
const fieldErrors = reactive({ username: "", email: "", password: "" });
const banner = ref<string | null>(null);
const busy = ref(false);

function validate(): boolean {
  fieldErrors.username = "";
  fieldErrors.email = "";
  fieldErrors.password = "";

  if (!username.value.trim()) {
    fieldErrors.username = t("validation.required");
  } else if (!USERNAME_RE.test(username.value.trim())) {
    fieldErrors.username = t("validation.usernameFormat");
  }

  if (!email.value.trim()) {
    fieldErrors.email = t("validation.required");
  } else if (!isValidEmail(email.value)) {
    fieldErrors.email = t("validation.emailInvalid");
  }

  if (!password.value) {
    fieldErrors.password = t("validation.required");
  } else if (password.value.length < PASSWORD_MIN) {
    fieldErrors.password = t("validation.passwordLength");
  }

  return !fieldErrors.username && !fieldErrors.email && !fieldErrors.password;
}

async function submit(): Promise<void> {
  banner.value = null;
  if (!validate()) return;

  busy.value = true;
  try {
    await auth.register({
      username: username.value.trim(),
      email: email.value.trim(),
      password: password.value,
    });
    ui.toast(t("toast.registered"));
    await router.replace({ name: "generator" });
  } catch (caught) {
    const code = errorCode(caught);
    if (code === "username_taken") {
      fieldErrors.username = t("errors.username_taken");
    } else if (code === "email_taken") {
      fieldErrors.email = t("errors.email_taken");
    } else {
      banner.value =
        code === "validation_error"
          ? t("errors.validation_error")
          : errorMessage(caught);
    }
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="auth">
    <section class="card auth__card">
      <header class="auth__head">
        <h1 class="auth__title">{{ t("auth.register.title") }}</h1>
        <p class="page-head__subtitle">{{ t("auth.register.subtitle") }}</p>
      </header>

      <form class="form" novalidate @submit.prevent="submit">
        <div class="field">
          <label class="field__label" for="register-username">
            {{ t("auth.fields.username") }}
          </label>
          <input
            id="register-username"
            v-model="username"
            class="input"
            type="text"
            autocomplete="username"
            :aria-invalid="Boolean(fieldErrors.username)"
            :aria-describedby="
              fieldErrors.username
                ? 'register-username-error'
                : 'register-username-hint'
            "
          />
          <p
            v-if="fieldErrors.username"
            id="register-username-error"
            class="field__error"
          >
            {{ fieldErrors.username }}
          </p>
          <p v-else id="register-username-hint" class="field__hint">
            {{ t("auth.hints.username") }}
          </p>
        </div>

        <div class="field">
          <label class="field__label" for="register-email">
            {{ t("auth.fields.email") }}
          </label>
          <input
            id="register-email"
            v-model="email"
            class="input"
            type="email"
            autocomplete="email"
            :aria-invalid="Boolean(fieldErrors.email)"
            :aria-describedby="
              fieldErrors.email ? 'register-email-error' : undefined
            "
          />
          <p v-if="fieldErrors.email" id="register-email-error" class="field__error">
            {{ fieldErrors.email }}
          </p>
        </div>

        <div class="field">
          <label class="field__label" for="register-password">
            {{ t("auth.fields.password") }}
          </label>
          <input
            id="register-password"
            v-model="password"
            class="input"
            type="password"
            autocomplete="new-password"
            :aria-invalid="Boolean(fieldErrors.password)"
            :aria-describedby="
              fieldErrors.password
                ? 'register-password-error'
                : 'register-password-hint'
            "
          />
          <p
            v-if="fieldErrors.password"
            id="register-password-error"
            class="field__error"
          >
            {{ fieldErrors.password }}
          </p>
          <p v-else id="register-password-hint" class="field__hint">
            {{ t("auth.hints.password") }}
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
          {{ busy ? t("common.loading") : t("auth.register.submit") }}
        </button>
      </form>

      <p class="auth__switch">
        <span>{{ t("auth.register.hasAccount") }}</span>
        <RouterLink :to="{ name: 'login' }">
          {{ t("auth.register.toLogin") }}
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
