import globals from "globals";
import pluginJs from "@eslint/js";
import tseslint from "typescript-eslint";

export default [
  pluginJs.configs.recommended,
  ...tseslint.configs.recommended,
  {
    languageOptions: { globals: globals.browser },
    rules: {
      /* The base rule double-reports every site for TS files; the
         typescript-eslint variant understands TS declarations and covers
         plain JavaScript as well. */
      "no-unused-vars": "off",
      "@typescript-eslint/no-unused-vars": ["warn", { vars: "all", args: "after-used", ignoreRestSiblings: false }],
      "no-warning-comments": ["warn", {}],
      "no-irregular-whitespace": ["warn", {}],
      /* Diagnostics stay (error/warn/info/debug), the rule only flags raw
         debug printing via console.log. */
      "no-console": ["warn", { "allow": ["warn", "error", "info", "debug"] }]
    }
  },
  {
    /* The rollup plugins run in Node, not the browser. */
    files: ["plugins/**/*.js"],
    languageOptions: { globals: globals.node }
  },
  {
    /* Global excludes: the leading ** is required for the nested build
       outputs (wikidata-hdt/dist etc.), a bare "dist/" only matches the
       top level. The symlinked files resolve into the blog's and the
       theme's assets - site code, linted by their own repositories. */
    ignores: [
      "**/dist/",
      "**/*.d.ts",
      "touch/assets/js/openseadragon-annotorious3.ts",
      "hdr-canvas/assets/ts/image-slider.ts",
      ".eslintrc.mjs",
      "vite.config.js",
      "postcss.config.js"
    ]
  }
];
