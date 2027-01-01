import { defineStore } from "pinia";
import { computed, ref } from "vue";

import { api } from "@/api/client";
import type { LoginPayload, RegisterPayload, User } from "@/api/types";
import { usePracticeStore } from "@/stores/practice";
import { useTrainerSettingsStore } from "@/stores/trainerSettings";

export const useAuthStore = defineStore("auth", () => {
  const user = ref<User | null>(null);
  const ready = ref(false);
  const isAuth = computed(() => user.value !== null);
  // The panel address itself is the guard (`router/index.ts`): a role alone
  // opens nothing, because the path has to match the live token too.
  const isAdmin = computed(() => user.value?.role === "admin");

  /** Restore the cookie session on boot; a 401 simply means "guest". */
  async function fetchMe(): Promise<void> {
    try {
      user.value = await api.me();
    } catch {
      user.value = null;
    } finally {
      ready.value = true;
    }
  }

  // The cached trainer snapshot and the practice session (its track, clock
  // and mix) must not leak into another account's session.
  function resetPerUserStores(): void {
    useTrainerSettingsStore().reset();
    usePracticeStore().reset();
  }

  async function login(payload: LoginPayload): Promise<User> {
    user.value = await api.login(payload);
    resetPerUserStores();
    return user.value;
  }

  async function register(payload: RegisterPayload): Promise<User> {
    user.value = await api.register(payload);
    resetPerUserStores();
    return user.value;
  }

  async function logout(): Promise<void> {
    await api.logout();
    user.value = null;
    resetPerUserStores();
  }

  return {
    user,
    ready,
    isAuth,
    isAdmin,
    fetchMe,
    login,
    register,
    logout,
  };
});
