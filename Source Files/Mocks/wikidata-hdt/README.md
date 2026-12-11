Wikidata Mock
=============

This directory contains triple store based approaches, no need to query wikidata directly

# Headless PDF rendering

`render.html` loads the committed `assets/js/shortcodes/graph-viz.js` bundle
(WASM is inlined) and exposes the exported SVG on `window.__graphSvg` after the
`graph-ready` event. `scripts/render-graph-pdf.mjs` serves it via `npm run
render-graph-pdf`, prints it to `content/post/blog-visualisation/graph.pdf`
(page size fixed to the previous MediaBox via `scripts/fix-pdf-mediabox.py`,
because Chrome quantizes paper sizes to a 1/300 inch grid) and regenerates the
JPG/WebP derivatives. `scripts/setup.sh` runs it when `RENDER_GRAPH_PDF` is set.

# TODO

* Graph visualisation
  * As web component, draft done
  * Bundle as a JS artifact, draft done
  * Use different borders for entity types, done, but nor completely configured
* Check federated SPARQL: https://github.com/oxigraph/oxigraph/issues/1631
* Visualisation
  * 'mul' entries not always working
  * Fullscreen (See https://github.com/KonradHoeffner/hdt/issues/107#issuecomment-4295799504)
  * WebGL (See enabled WebGL acceleration)
