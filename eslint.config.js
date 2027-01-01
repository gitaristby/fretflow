// Lint setup of the repository. Only the core rules are used: no plugins, so
// the root keeps a short dependency list.
import tsParser from "@typescript-eslint/parser";
import vueParser from "vue-eslint-parser";

export default [
  {
    ignores: [
      "**/node_modules/**",
      "**/dist/**",
      "**/.vite/**",
      "**/generated/**",
      "**/build/**",
      ".venv/**",
      "data/**",
      "backend/app/static/**",
    ],
  },
  // `.js` stays plain ESM (espree); TypeScript and `<script lang="ts">` get a parser.
  { files: ["**/*.ts"], languageOptions: { parser: tsParser } },
  {
    files: ["**/*.vue"],
    languageOptions: {
      parser: vueParser,
      parserOptions: { parser: tsParser, extraFileExtensions: [".vue"] },
    },
  },
];
