// For more info, see https://github.com/storybookjs/eslint-plugin-storybook#configuration-flat-config-format
import storybook from "eslint-plugin-storybook";

import nextPlugin from "@next/eslint-plugin-next";
import eslint from "@eslint/js";
import tseslint from "typescript-eslint";

export default [{
  ignores: [".next/**", ".next-*/**", "storybook-static/**", "node_modules/**", "next-env.d.ts", "llm-e2e/reports/runs/**"],
}, eslint.configs.recommended, ...tseslint.configs.recommended, {
  files: ["scripts/**/*.mjs"],
  languageOptions: {
    globals: Object.fromEntries(["process", "URL", "setTimeout", "fetch", "AbortSignal", "console"].map(name => [name, "readonly"])),
  },
}, {
  files: ["**/*.{ts,tsx}"],
  languageOptions: {
    globals: {
      console: "readonly",
      document: "readonly",
      HTMLElement: "readonly",
      window: "readonly",
    },
    parserOptions: {
      ecmaFeatures: {
        jsx: true,
      },
    },
  },
  plugins: {
    "@next/next": nextPlugin,
  },
  rules: {
    ...nextPlugin.configs.recommended.rules,
    ...nextPlugin.configs["core-web-vitals"].rules,
  },
}, ...storybook.configs["flat/recommended"]];
