import { Hdt, __wbg_set_wasm } from '@projektemacher/hdt/hdt_bg.js';
import * as hdtGlue from '@projektemacher/hdt/hdt_bg.js';
import init_oxigraph, * as oxigraph from "oxigraph/web.js";

import { loadWasm as loadHdtWasm } from '@projektemacher/hdt/hdt_bg.wasm';
import wasm_oxigraph from 'oxigraph/web_bg.wasm';

import.meta.url = '';

if (window) {
  import.meta.url = window.location.origin;
}

const DOWNLOAD_TIMEOUT_MS = 30_000;

// Cached once; both WASM modules must be ready before loading an HDT file.
const wasmReady: Promise<void> = (async () => {
  const hdt = await loadHdtWasm({ './hdt_bg.js': hdtGlue });
  __wbg_set_wasm(hdt.exports);
  (hdt.exports as WebAssembly.Exports & { __wbindgen_start(): void }).__wbindgen_start();
  await init_oxigraph({ wasm_oxigraph });
})();

function parseTerm(value: string, position: "subject" | "predicate" | "object"): oxigraph.Term {
  if (value.startsWith("_:")) {
    return oxigraph.blankNode(value.slice(2));
  }

  if (position === "object" && value.startsWith('"')) {
    const lastQuote = value.lastIndexOf('"');
    if (lastQuote <= 0) return oxigraph.literal(value.slice(1));

    const text = value.substring(1, lastQuote);
    const suffix = value.substring(lastQuote + 1);

    if (suffix.startsWith("@")) {
      return oxigraph.literal(text, suffix.slice(1));
    }

    if (suffix.startsWith("^^")) {
      const dt = suffix.slice(2);
      const clean = dt.startsWith("<") && dt.endsWith(">") ? dt.slice(1, -1) : dt;
      return oxigraph.literal(text, oxigraph.namedNode(clean));
    }

    return oxigraph.literal(text);
  }

  const clean = value.startsWith("<") && value.endsWith(">") ? value.slice(1, -1) : value;
  return oxigraph.namedNode(clean);
}

export function hdtToOxigraph(hdt: Hdt): oxigraph.Store {
  const store = new oxigraph.Store();

  const ids = hdt.triple_ids_with_pattern(null, null, null);
  const strings = hdt.ids_to_strings(ids);

  for (let i = 0; i < strings.length; i += 3) {
    try {
      store.add(
        oxigraph.quad(
          /* The HDT strings are parsed leniently per position (invalid
             triples are skipped below), the position downcasts the common
             Term union to the quad parameter types. */
          parseTerm(strings[i], "subject") as oxigraph.Quad_Subject,
          parseTerm(strings[i + 1], "predicate") as oxigraph.Quad_Predicate,
          parseTerm(strings[i + 2], "object") as oxigraph.Quad_Object,
          oxigraph.defaultGraph()
        )
      );
    } catch (e) {
      console.warn("Skip:", strings[i], strings[i + 1], strings[i + 2], e);
    }
  }

  return store;
}

export async function loadHdtFromUrl(url: string): Promise<oxigraph.Store> {
  // Ensure both WASM modules are fully initialized before
  // instantiating Hdt or oxigraph.Store.
  await wasmReady;

  const controller = new AbortController();
  const timeoutId = setTimeout(
    () => controller.abort(new DOMException(`Download timed out after ${DOWNLOAD_TIMEOUT_MS} ms`, "TimeoutError")),
    DOWNLOAD_TIMEOUT_MS
  );

  let response: Response;
  try {
    response = await fetch(url, { signal: controller.signal });
  } catch (networkError) {
    const message = networkError instanceof Error ? networkError.message : String(networkError);
    const isTimeout = networkError instanceof DOMException && networkError.name === "AbortError";
    throw new Error(
      isTimeout
        ? `Download of "${url}" timed out after ${DOWNLOAD_TIMEOUT_MS} ms`
        : `Network error while fetching HDT file from "${url}": ${message}`,
      { cause: networkError }
    );
  } finally {
    clearTimeout(timeoutId);
  }

  if (!response.ok) {
    throw new Error(`Failed to fetch HDT file from "${url}": HTTP ${response.status} ${response.statusText}`);
  }

  let buffer: ArrayBuffer;
  try {
    buffer = await response.arrayBuffer();
  } catch (readError) {
    const message = readError instanceof Error ? readError.message : String(readError);
    throw new Error(`Error reading response body from "${url}": ${message}`, { cause: readError });
  }

  if (buffer.byteLength === 0) {
    throw new Error(`HDT file from "${url}" is empty (0 bytes)`);
  }

  let hdt: Hdt;
  try {
    hdt = await new Hdt(new Uint8Array(buffer));
  } catch (parseError) {
    const message = parseError instanceof Error ? parseError.message : String(parseError);
    throw new Error(`Error parsing HDT data from "${url}" (${buffer.byteLength} bytes): ${message}`, { cause: parseError });
  }

  const store = hdtToOxigraph(hdt);
  console.info(`Successfully loaded HDT file from "${url}" with ${store.size} quads`);
  hdt.free();
  return store;
}