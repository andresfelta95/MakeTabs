import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

// `npm run lint` had no config since the ESLint 9 upgrade (flat config only),
// so it failed before linting anything. This is the minimal useful set:
// recommended JS + TypeScript rules and the two React hooks rules.
export default tseslint.config(
  { ignores: ["dist", "node_modules"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
    },
  },
  {
    files: ["dev/**/*.mjs", "test/**/*.mjs", "*.config.js"],
    extends: [js.configs.recommended],
    languageOptions: { globals: globals.node },
  }
);
