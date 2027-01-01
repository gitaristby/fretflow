import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";

import { i18n } from "@/locales";
import { useAuthStore } from "@/stores/auth";
import AdminView from "@/views/AdminView.vue";
import CatalogView from "@/views/CatalogView.vue";
import GeneratorView from "@/views/GeneratorView.vue";
import HomeView from "@/views/HomeView.vue";
import ImportView from "@/views/ImportView.vue";
import LibraryView from "@/views/LibraryView.vue";
import LoginView from "@/views/LoginView.vue";
import NotFoundView from "@/views/NotFoundView.vue";
import PracticeView from "@/views/PracticeView.vue";
import ProfileView from "@/views/ProfileView.vue";
import RegisterView from "@/views/RegisterView.vue";
import UploadView from "@/views/UploadView.vue";

const routes: RouteRecordRaw[] = [
  {
    path: "/",
    name: "home",
    component: HomeView,
    meta: { nav: null, docTitle: null },
  },
  {
    // Native generator page: the form and its result card live in the SPA.
    path: "/generator",
    name: "generator",
    component: GeneratorView,
    meta: { requiresAuth: true, nav: "generator", docTitle: "nav.generator" },
  },
  {
    // Public: guests browse the catalog, listen and like counts; practice stays
    // disabled inside the card until they sign in.
    path: "/catalog",
    name: "catalog",
    component: CatalogView,
    meta: { nav: "catalog", docTitle: "nav.catalog" },
  },
  {
    path: "/library",
    name: "library",
    component: LibraryView,
    meta: { requiresAuth: true, nav: "library", docTitle: "nav.library" },
  },
  {
    // Links and the old plan used a separate page; the liked list now lives in
    // a library tab, so this path stays as a deep link into it.
    path: "/liked",
    redirect: { name: "library", query: { tab: "liked" } },
  },
  {
    path: "/upload",
    name: "upload",
    component: UploadView,
    meta: { requiresAuth: true, nav: "import", docTitle: "nav.import" },
  },
  {
    path: "/import/:id",
    name: "import",
    component: ImportView,
    meta: { requiresAuth: true, nav: "import", docTitle: "import.title" },
  },
  {
    // Public user page: the profile, its activity feed and its tracks are
    // readable without a session; only practice and likes need an account.
    path: "/u/:username",
    name: "profile",
    component: ProfileView,
    meta: { nav: null },
  },
  {
    path: "/t/:id/practice",
    name: "practice",
    component: PracticeView,
    // The trainer needs the full viewport, not the centered content column.
    meta: {
      requiresAuth: true,
      fullBleed: true,
      nav: "library",
      docTitle: "practice.title",
    },
  },
  {
    path: "/login",
    name: "login",
    component: LoginView,
    meta: { guestOnly: true, docTitle: "auth.login.title" },
  },
  {
    path: "/register",
    name: "register",
    component: RegisterView,
    meta: { guestOnly: true, docTitle: "auth.register.title" },
  },
  {
    // The panel lives at a random root path that the server regenerates on
    // every start (`backend/app/core/admin.py`). Deliberately not `/admin`:
    // there is nothing stable to probe, and the link is built from the address
    // the API hands to an admin, never from a literal in the bundle.
    path: "/:adminPath",
    name: "admin",
    component: AdminView,
    meta: { adminOnly: true, nav: null, docTitle: "admin.title" },
  },
  {
    path: "/:pathMatch(.*)*",
    name: "not-found",
    component: NotFoundView,
    meta: { docTitle: "notFound.title" },
  },
];

// The SPA is served from the site root (`base: "/"` in vite.config.ts), so the
// history base is the build base as well.
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior: () => ({ top: 0 }),
});

/** The panel address of this process, when the caller is its admin. */
function adminPath(): string | null {
  const user = useAuthStore().user;
  return user?.admin_path && user.role === "admin" ? user.admin_path : null;
}

router.beforeEach((to) => {
  // Checked before `requiresAuth`: a stranger who types a random root path must
  // land on the ordinary not-found page, not on a login form that would mark
  // the path as something special.
  if (to.meta.adminOnly) {
    const segment = "/" + String(to.params.adminPath ?? "");
    if (adminPath() !== segment) {
      return {
        name: "not-found",
        params: { pathMatch: to.path.split("/").filter(Boolean) },
      };
    }
    return true;
  }
  const auth = useAuthStore();
  if (to.meta.requiresAuth && !auth.isAuth) {
    return { name: "login", query: { redirect: to.fullPath } };
  }
  if (to.meta.guestOnly && auth.isAuth) {
    return { name: "generator" };
  }
  return true;
});

// The document title names the current page: a browser tab, a screen reader
// and a history entry all describe where the user is, in the chosen locale.
router.afterEach((to) => {
  const t = i18n.global.t;
  const appName = t("app.name");
  let page = "";
  if (to.name === "profile") {
    page = t("doc.profile", { username: String(to.params.username ?? "") });
  } else if (to.meta.docTitle) {
    page = t(to.meta.docTitle as string);
  }
  document.title = page
    ? t("doc.title", { page, app: appName })
    : t("doc.titleRoot", { app: appName, tagline: t("app.tagline") });
});

export default router;
