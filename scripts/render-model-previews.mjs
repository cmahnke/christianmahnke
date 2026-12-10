#!/usr/bin/env node
/**
 * render-model-previews.mjs - dynamically render preview images for the 3D
 * model shortcodes into the page bundles.
 *
 * Scans content for `{{< aframe-3d-model >}}` and `{{< hdr-model >}}`
 * usages and headlessly renders each referenced .glb the same way the site
 * does (three.js GLTFLoader + MeshBasicMaterial pass, like hdr-model.ts /
 * the A-Frame materialization), then writes the PNG into the USING page's
 * bundle as `preview.png` - the exact asset the IIIF presentation
 * manifests paint as the model's canvas and the og:image pipeline reads
 * (params.preview.image).
 *
 * Restricted to pages with pdf-article output: these are the articles
 * whose IIIF manifests ship the models.
 *
 * The generated `preview.png` files are NOT committed - they are gitignored
 * via the content preview pattern in .gitignore: scripts/setup.sh runs this
 * renderer after the theme init scripts (node dependencies + Puppeteer
 * browser), before any hugo build - the IIIF manifest template fails the
 * build without the previews. Run manually via `npm run render-model-previews`
 * when a model changed.
 *
 * GPU-less CI: the renderer launches Chromium with the same software-GL
 * flag set vivliostyle-batch-cli uses in its chromeArgs (SwiftShader /
 * ANGLE) - keep in sync with
 * node_modules/@projektemacher/vivliostyle-batch-cli/src/render/chrome.ts.
 * Two CI flags go beyond that subset: --no-sandbox (runners like
 * ubuntu-24.04+ disable unprivileged user namespaces via AppArmor, so
 * Chrome's own sandbox can't start) and --disable-dev-shm-usage (small
 * /dev/shm on CI containers) - the same override used by the theme's
 * other Puppeteer scripts (e.g. check-js-browser-errors.mjs).
 *
 * Usage:
 *   node scripts/render-model-previews.mjs [path-fragment ...]
 *   npm run render-model-previews
 * Without arguments every pdf-article page using one of the shortcodes is
 * rendered; arguments filter by content path fragment (e.g.
 * uv-photogrammetry).
 */

import { createServer } from 'node:http';
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const CONTENT_ROOT = join(REPO_ROOT, 'content');
const OUTPUT_SIZE = 2048; // square canvas, transparent background

// Software-GL flags for GPU-less runners - keep in sync with
// @projektemacher/vivliostyle-batch-cli src/render/chrome.ts (subset).
// --no-sandbox / --disable-dev-shm-usage are CI additions beyond that
// subset, unconditional like in the theme's other Puppeteer scripts.
const CHROME_ARGS = [
  '--no-sandbox',
  '--disable-dev-shm-usage',
  '--disable-field-trial-config',
  '--disable-back-forward-cache',
  '--disable-component-update',
  '--no-default-browser-check',
  '--disable-features=IsolateOrigins,site-per-process',
  '--enable-unsafe-swiftshader',
  '--use-angle=swiftshader',
  '--enable-unsafe-webgpu',
  '--disable-web-security',
  '--hide-scrollbars',
  '--mute-audio',
  '--force-device-scale-factor=1'
];

// Harness page: importmap resolves three from node_modules, the model is
// served from the content tree by the local server started below.
const HARNESS = `<!DOCTYPE html>
<html><head><meta charset="utf-8">
<script type="importmap">
{"imports": {
  "three": "/node_modules/three/build/three.module.js",
  "three/examples/jsm/": "/node_modules/three/examples/jsm/"
}}
</script>
<style>html,body{margin:0;background:transparent}</style>
</head><body>
<canvas id="preview" width="0" height="0"></canvas>
<script type="module">
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

const params = Object.fromEntries(new URLSearchParams(location.search));
const canvas = document.querySelector('#preview');
const size = Number(params.size || ${OUTPUT_SIZE});

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 100);
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setClearColor(0x000000, 0);

new GLTFLoader().load(params.model, (gltf) => {
  const model = gltf.scene;
  model.traverse((element) => {
    if (!element.isMesh) return;
    const flat = new THREE.MeshBasicMaterial();
    THREE.MeshBasicMaterial.prototype.copy.call(flat, element.material);
    element.material = flat;
  });
  scene.add(model);

  // Auto-frame: bounding sphere of the model, camera slightly elevated on
  // +Z looking at the centre.
  const box = new THREE.Box3().setFromObject(model);
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const center = sphere.center.clone();
  model.position.sub(center);
  const distance = sphere.radius / Math.sin((camera.fov / 2) * (Math.PI / 180)) * 1.05;
  camera.position.set(0, distance * 0.25, distance);
  camera.lookAt(0, 0, 0);

  renderer.setPixelRatio(1);
  renderer.setSize(size, size, false);
  camera.aspect = 1;
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
  window.__done = canvas.toDataURL('image/png');
}, undefined, (error) => { window.__error = String(error); });
</script>
</body></html>`;

function listContentFiles() {
  const out = [];
  const stack = [CONTENT_ROOT];
  while (stack.length > 0) {
    const current = stack.pop();
    let entries;
    try {
      entries = readdirSync(current, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      const full = join(current, entry.name);
      if (entry.isDirectory()) stack.push(full);
      else if (entry.name === 'index.md') out.push(full);
    }
  }
  return out;
}

function findModels(file) {
  const raw = readFileSync(file, 'utf8');
  // Cheap pdf-article check: the outputs list lives in the frontmatter.
  const frontmatter = raw.split('---')[1] ?? '';
  if (!frontmatter.includes('pdf-article')) return { models: [], missing: [] };
  const pageDir = dirname(relative(CONTENT_ROOT, file));
  const models = [];
  const missing = [];
  const re = /\{\{<\s*(aframe-3d-model|hdr-model)\s+([^>]*?)>}}/g;
  let match;
  while ((match = re.exec(raw)) !== null) {
    const src = (match[2].match(/(?:src|model)=("?)([^"\s]+)\1/) || [])[2];
    if (!src) {
      console.warn(`[render-model-previews] !! no src/model in ${match[1]} (${relative(CONTENT_ROOT, file)})`);
      continue;
    }
    const modelPath = src.startsWith('/')
      ? join(CONTENT_ROOT, src.slice(1))
      : join(CONTENT_ROOT, pageDir, src);
    if (!existsSync(modelPath)) {
      console.warn(`[render-model-previews] !! model not found: ${relative(CONTENT_ROOT, modelPath)} (${relative(CONTENT_ROOT, file)})`);
      missing.push(relative(CONTENT_ROOT, modelPath));
      continue;
    }
    models.push({ shortcode: match[1], modelPath, pageDir });
  }
  return { models, missing };
}

function resolveBrowserExecutable() {
  // Same lookup order as @projektemacher/vivliostyle-batch-cli
  // src/render/chrome.ts (keep in sync).
  const home = process.env.HOME ?? process.env.USERPROFILE ?? '';
  const puppeteerCache = process.env.PUPPETEER_CACHE_DIR ?? join(home, '.cache', 'puppeteer');
  const cacheRoot = join(puppeteerCache, 'chrome');
  const candidates = [];
  if (existsSync(cacheRoot)) {
    for (const build of readdirSync(cacheRoot)) {
      for (const flavour of readdirSync(join(cacheRoot, build))) {
        candidates.push(
          join(cacheRoot, build, flavour, 'chrome-linux64', 'chrome'),
          join(cacheRoot, build, flavour, 'chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'),
          join(cacheRoot, build, flavour, 'chrome-mac-x64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing')
        );
      }
    }
  }
  if (process.platform === 'darwin') {
    candidates.push('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium');
  } else {
    candidates.push('/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/snap/bin/chromium');
  }
  return candidates.find((candidate) => existsSync(candidate)) ?? null;
}

async function renderModel(origin, modelPath) {
  const puppeteerModule = await import('puppeteer');
  const puppeteer = puppeteerModule.default ?? puppeteerModule;
  let executablePath;
  try {
    executablePath = await puppeteer.executablePath();
  } catch {
    executablePath = resolveBrowserExecutable();
  }
  if (!executablePath || !existsSync(executablePath)) {
    throw new Error('No Chrome/Chromium found (puppeteer cache and system locations)');
  }
  const browser = await puppeteer.launch({
    executablePath,
    headless: true,
    args: CHROME_ARGS
  });
  try {
    const page = await browser.newPage();
    const modelUrl = `${origin}/content/${relative(CONTENT_ROOT, modelPath).split('\\').join('/')}`;
    const harnessUrl = `${origin}/__model-preview-harness.html?model=${encodeURIComponent(modelUrl)}`;
    await page.goto(harnessUrl, { waitUntil: 'networkidle0', timeout: 120000 });
    const result = await page.evaluate(() => ({ done: window.__done || null, error: window.__error || null }));
    if (result.error) throw new Error(`renderer error: ${result.error}`);
    if (!result.done || !result.done.startsWith('data:image/png;base64,')) {
      throw new Error('renderer produced no PNG (window.__done missing)');
    }
    return Buffer.from(result.done.slice('data:image/png;base64,'.length), 'base64');
  } finally {
    await browser.close();
  }
}

function startServer() {
  const server = createServer((req, res) => {
    const url = new URL(req.url, 'http://localhost');
    let path = decodeURIComponent(url.pathname);
    if (path === '/__model-preview-harness.html') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(HARNESS);
      return;
    }
    let filePath;
    if (path.startsWith('/node_modules/')) {
      filePath = join(REPO_ROOT, path.slice(1));
    } else if (path.startsWith('/content/')) {
      filePath = join(CONTENT_ROOT, path.slice('/content/'.length));
    } else {
      res.writeHead(404);
      res.end('not found');
      return;
    }
    if (!filePath.startsWith(REPO_ROOT) || !existsSync(filePath) || !statSync(filePath).isFile()) {
      res.writeHead(404);
      res.end('not found');
      return;
    }
    const types = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.glb': 'model/gltf-binary', '.png': 'image/png' };
    const type = path.endsWith('.js') ? types['.js'] : path.endsWith('.glb') ? types['.glb'] : 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': type });
    res.end(readFileSync(filePath));
  });
  return new Promise((resolvePromise) => {
    server.listen(0, '127.0.0.1', () => resolvePromise({
      server,
      origin: `http://127.0.0.1:${server.address().port}`
    }));
  });
}

const args = process.argv.slice(2);
const { server, origin } = await startServer();
let generated = 0;
const missing = [];
try {
  for (const file of listContentFiles()) {
    const { models, missing: pageMissing } = findModels(file);
    missing.push(...pageMissing);
    if (models.length === 0) continue;
    if (models.length > 1) {
      console.warn(`[render-model-previews] !! ${relative(CONTENT_ROOT, file)} uses ${models.length} 3D models - all would overwrite preview.png, rendering only the first`);
    }
    if (args.length > 0 && !args.some((fragment) => relative(CONTENT_ROOT, file).includes(fragment))) continue;
    const model = models[0];
    const outFile = join(CONTENT_ROOT, model.pageDir, 'preview.png');
    console.log(`[render-model-previews] ${model.shortcode} ${relative(CONTENT_ROOT, model.modelPath)} -> ${relative(REPO_ROOT, outFile)}`);
    const png = await renderModel(origin, model.modelPath);
    mkdirSync(dirname(outFile), { recursive: true });
    writeFileSync(outFile, png);
    console.log(`[render-model-previews] generated ${relative(REPO_ROOT, outFile)} (${png.length} bytes)`);
    generated += 1;
  }
} finally {
  server.close();
}
console.log(`[render-model-previews] done, ${generated} preview(s) generated`);
if (missing.length > 0) {
  console.error(`[render-model-previews] !! ${missing.length} referenced model(s) missing, previews incomplete (see warnings above)`);
  process.exitCode = 1;
}
if (generated === 0) process.exitCode = 1;
