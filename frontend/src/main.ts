import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/primitives.css";
import "./styles/top-bar.css";
import "./styles/track-card.css";
import "./styles/track-table.css";
import "./styles/player.css";
import "./styles/profile.css";
import "./styles/pages.css";
import "./styles/generator.css";
import "./styles/importer.css";
import "./styles/practice/practice.css";
import "./styles/admin.css";

import { createPinia } from "pinia";
import { createApp } from "vue";

import App from "./App.vue";
import { i18n } from "./locales";
import router from "./router";
import { useAuthStore } from "./stores/auth";

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(i18n);

// Restore the cookie session before the router resolves the first route: the
// guards read `isAuth` synchronously, so installing the router earlier made
// every deep link (and every reload) of a protected page land on /login.
const auth = useAuthStore(pinia);
void auth.fetchMe().finally(async () => {
  app.use(router);
  await router.isReady();
  app.mount("#app");
});
