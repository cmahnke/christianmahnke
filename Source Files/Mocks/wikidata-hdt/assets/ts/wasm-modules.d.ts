/*
 * Ambient declarations for modules the bundler resolves at build time and
 * for packages that ship no usable types for the imported entry points.
 * Script-file declarations: these must stay global ambient modules, they
 * cannot live in a module file.
 */

/**
 * Matches the declaration shipped by @projektemacher/rollup-plugin-wasm-brotli:
 * the plugin rewrites every *.wasm import into an inline loader. The plugin's
 * own types/index.d.ts is not part of the tsc program.
 */
declare module '*.wasm' {
  export function loadWasm(imports?: WebAssembly.Imports): Promise<WebAssembly.Instance>;

  export function getWasmBytes(): Uint8Array;

  export default loadWasm;
}

/**
 * cytoscape-svg ships no type declarations.
 */
declare module 'cytoscape-svg';

/**
 * The blog imports the raw wasm-bindgen glue directly (instead of the
 * auto-initializing main entry) to control when the WASM module is
 * instantiated - the package types only cover the main entry (hdt.d.ts).
 */
declare module '@projektemacher/hdt/hdt_bg.js' {
  export class Hdt {
    constructor(data: Uint8Array);
    ids_to_strings(ids: Uint32Array): string[];
    triple_ids_with_pattern(sp?: string | null, pp?: string | null, op?: string | null): Uint32Array;
    free(): void;
  }
  export function __wbg_set_wasm(val: unknown): void;
}
