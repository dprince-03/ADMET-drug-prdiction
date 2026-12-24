// eslint-config-next 16 ships a flat config array, so no FlatCompat shim is needed.
import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  {
    ignores: [".next/**", "out/**", "node_modules/**", "public/RDKit_minimal.js"],
  },
  ...nextCoreWebVitals,
  {
    rules: {
      // CR-8: no TypeScript anywhere. Catch an accidental .ts/.tsx import early, rather than
      // discovering it when someone adds a tsconfig.json to "make the error go away".
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["**/*.ts", "**/*.tsx"], message: "No TypeScript in this project (CR-8)." },
          ],
        },
      ],
    },
  },
];

export default config;
