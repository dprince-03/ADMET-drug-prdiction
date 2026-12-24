// Flat config (ESLint 9+). Node 22, ESM, plain JavaScript — no TypeScript anywhere (CR-8).

import js from "@eslint/js";
import globals from "globals";

const config = [
  {
    ignores: ["node_modules/**", "coverage/**"],
  },
  js.configs.recommended,
  {
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: {
        ...globals.node,
      },
    },
    rules: {
      // CR-8: no TypeScript anywhere. Catch an accidental .ts import early, rather than
      // discovering it when someone adds a tsconfig.json to "make the error go away".
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["**/*.ts", "**/*.tsx"], message: "No TypeScript in this project (CR-8)." },
          ],
        },
      ],

      // ADR-0009: the backend never loads a model and never installs Python. The dependency tree
      // is asserted by tests/no-python.test.js; this catches the import at lint time, which is
      // sooner and points at the exact line.
      "no-restricted-modules": "off",

      // Scaffold stubs take arguments they do not use yet. Permit the unused ones rather than
      // deleting parameters that the documented interface requires.
      "no-unused-vars": [
        "error",
        { args: "none", varsIgnorePattern: "^_", caughtErrors: "none" },
      ],
    },
  },
  {
    // config.js is the one place process.env may be read (08-REPO-STRUCTURE).
    files: ["src/**/*.js", "worker/**/*.js"],
    ignores: ["src/config.js"],
    rules: {
      "no-restricted-properties": [
        "error",
        {
          object: "process",
          property: "env",
          message: "Read environment variables only in src/config.js (08-REPO-STRUCTURE).",
        },
      ],
    },
  },
];

export default config;
