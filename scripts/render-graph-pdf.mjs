#!/usr/bin/env node
/* Renders content/post/blog-visualisation/graph.pdf headlessly via
   Source Files/Mocks/wikidata-hdt/render.html (rdf-graph web component +
   inlined HDT/Oxigraph WASM). Page size is forced to the MediaBox of the
   currently committed PDF and verified afterwards; the committed JPG/WebP
   derivatives are regenerated with the same ImageMagick flags setup.sh uses. */

import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { createWriteStream } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { Readable } from 'node:stream';
import { fileURLToPath } from 'node:url';
import { pipeline } from 'node:stream/promises';
import express from 'express';
import puppeteer from 'puppeteer';

const REPO = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(REPO, '..');
const RENDER_HTML = path.join(ROOT, 'Source Files', 'Mocks', 'wikidata-hdt', 'render.html');
const POST_DIR = path.join(ROOT, 'content', 'post', 'blog-visualisation');
const PDF_TARGET = path.join(POST_DIR, 'graph.pdf');
const HDT_PATH = path.join(ROOT, 'docs', 'meta', 'wikidata', 'enriched_entities.hdt');
const HDT_URL = 'https://christianmahnke.de/meta/wikidata/enriched_entities.hdt';
const FALLBACK_SIZE_PT = 2382.999;
const VIEWPORT = 3000;
const RENDER_TIMEOUT_MS = 20 * 60 * 1000;
const SIZE_TOLERANCE = 0.01;

const log = (message) => console.log(`[graph-pdf] ${message}`);
const die = (message) => {
  console.error(`[graph-pdf] ERROR: ${message}`);
  process.exit(1);
};

function mediaBoxes(pdfPath) {
  const data = readFileSync(pdfPath).toString('latin1');
  const boxes = [...data.matchAll(/\/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)/g)]
    .map((match) => match.slice(1).map(Number));
  const pages = [...data.matchAll(/\/Type\s*\/Page(?!s)/g)].length;
  return { boxes, pages };
}

function uniformSize(boxes) {
  const sizes = new Set(boxes.map((box) => `${box[2]}x${box[3]}`));
  return sizes.size === 1 ? boxes[0].slice(2) : null;
}

async function targetSizePt() {
  if (existsSync(PDF_TARGET)) {
    const current = mediaBoxes(PDF_TARGET);
    const size = uniformSize(current.boxes);
    if (size && Number.isFinite(size[0]) && size[0] > 0) {
      log(`Target page size from current PDF: ${size[0]}x${size[1]} pt (${current.pages} pages)`);
      return size;
    }
    log('Could not read MediaBox from current PDF, using fallback');
  } else {
    log('No existing PDF, using fallback page size');
  }
  return [FALLBACK_SIZE_PT, FALLBACK_SIZE_PT];
}

async function ensureHdt() {
  if (existsSync(HDT_PATH)) {
    log(`HDT file present (${statSync(HDT_PATH).size} bytes)`);
    return;
  }
  log(`HDT file missing, downloading from ${HDT_URL}`);
  mkdirSync(path.dirname(HDT_PATH), { recursive: true });
  const response = await fetch(HDT_URL);
  if (!response.ok || !response.body) die(`HDT download failed: HTTP ${response.status}`);
  await pipeline(Readable.fromWeb(response.body), createWriteStream(HDT_PATH));
  log(`HDT file downloaded (${statSync(HDT_PATH).size} bytes)`);
}

function startServer() {
  const app = express();
  app.disable('x-powered-by');
  app.use('/assets', express.static(path.join(ROOT, 'assets'), { maxAge: 0 }));
  app.use('/meta', express.static(path.join(ROOT, 'docs', 'meta'), { maxAge: 0 }));
  app.get('/render.html', (_request, response) => response.sendFile(RENDER_HTML));
  app.use('/favicon.ico', (_request, response) => response.status(204).end());
  return new Promise((resolve) => {
    const server = app.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port }));
  });
}

function printHtml(svg, sizePt, shrinkPt) {
  return `<!doctype html>
<html><head><meta charset="utf-8">
<style>
  @page { margin: 0; }
  html, body { margin: 0; padding: 0; overflow: hidden; }
  svg { width: ${sizePt[0]}pt; height: ${sizePt[1] - shrinkPt}pt; display: block; }
</style></head>
<body>${svg}</body></html>`;
}

function verifyPdf(pdfPath, sizePt) {
  const { boxes, pages } = mediaBoxes(pdfPath);
  if (pages !== 1) die(`Expected 1 page, found ${pages}`);
  if (boxes.length === 0) die('No MediaBox found in generated PDF');
  for (const box of boxes) {
    if (Math.abs(box[2] - sizePt[0]) > SIZE_TOLERANCE || Math.abs(box[3] - sizePt[1]) > SIZE_TOLERANCE) {
      die(`MediaBox ${box[2]}x${box[3]} pt does not match target ${sizePt[0]}x${sizePt[1]} pt`);
    }
  }
  log(`Verified MediaBox ${boxes[0][2]}x${boxes[0][3]} pt on 1 page`);
}

function renderDerivatives() {
  log('Regenerating JPG/WebP derivatives');
  execFileSync('convert', [
    '-flatten', '-density', '300', `${PDF_TARGET}[0]`, '-quality', '100', `${PDF_TARGET}.jpg`,
  ], { cwd: ROOT, stdio: 'inherit' });
  execFileSync('convert', [
    '-density', '300', PDF_TARGET,
    '-quality', '90',
    '-define', 'webp:sampling-factor=1x1',
    '-define', 'webp:sharp-yuv=1',
    `${PDF_TARGET}.webp`,
  ], { cwd: ROOT, stdio: 'inherit' });
}

const sizePt = await targetSizePt();
await ensureHdt();

const { server, port } = await startServer();
const url = `http://127.0.0.1:${port}/render.html`;
log(`Serving renderer at ${url}`);

const browser = await puppeteer.launch();
let svg;
try {
  const page = await browser.newPage();
  await page.setViewport({ width: VIEWPORT, height: VIEWPORT, deviceScaleFactor: 1 });
  page.on('console', (message) => {
    const type = message.type();
    if (type === 'error' || type === 'warning') log(`page ${type}: ${message.text()}`);
  });
  page.on('pageerror', (error) => log(`page exception: ${error.message}`));

  log('Loading renderer, waiting for graph to render (this can take a while)…');
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(
    () => window.__graphSvg !== undefined || window.__graphError !== undefined,
    { timeout: RENDER_TIMEOUT_MS, polling: 1000 }
  );

  const failure = await page.evaluate(() => window.__graphError ?? null);
  if (failure) die(`Renderer reported: ${failure}`);
  svg = await page.evaluate(() => window.__graphSvg);
  const meta = await page.evaluate(() => window.__graphMeta);
  log(`SVG exported: ${meta.width}x${meta.height} px, ${meta.nodes} nodes, ${meta.edges} edges`);

  const printPage = await browser.newPage();
  const cdp = await printPage.createCDPSession();
  const tmpPdf = path.join(tmpdir(), `graph-${process.pid}.pdf`);
  /* Fractional page sizes can paginate a block of exactly page height by a
     rounding pixel (the empty 2nd page in the old manual export), so shrink
     the SVG block progressively until the output is a single page. */
  for (const shrinkPt of [0, 0.02, 0.1, 0.5, 2]) {
    await printPage.setContent(printHtml(svg, sizePt, shrinkPt), { waitUntil: 'load' });
    /* The old file's exact MediaBox (2382.999) is written by the inches-based
       paper size path; @page size would be quantized to 0.01 mm. Puppeteer's
       pdf() drops paperWidth/paperHeight, so printToPDF is called directly. */
    const result = await cdp.send('Page.printToPDF', {
      printBackground: true, scale: 1,
      paperWidth: sizePt[0] / 72, paperHeight: sizePt[1] / 72,
      marginTop: 0, marginBottom: 0, marginLeft: 0, marginRight: 0,
    });
    writeFileSync(tmpPdf, Buffer.from(result.data, 'base64'));
    const { boxes, pages } = mediaBoxes(tmpPdf);
    if (pages === 1) {
      log(`Printed at svg height -${shrinkPt} pt`);
      break;
    }
    log(`Got ${pages} pages at shrink ${shrinkPt} pt, retrying`);
  }
  /* Chrome quantizes paper sizes to a 1/300 inch grid (2382.999 pt is not
     representable), so the exact MediaBox of the old file is restored via
     pikepdf, which rebuilds the xref. */
  execFileSync('python3', [
    path.join(ROOT, 'scripts', 'fix-pdf-mediabox.py'),
    tmpPdf, String(sizePt[0]), String(sizePt[1]),
  ], { cwd: ROOT, stdio: 'inherit' });
  verifyPdf(tmpPdf, sizePt);
  renameSync(tmpPdf, PDF_TARGET);
  log(`Wrote ${PDF_TARGET}`);
  renderDerivatives();
} finally {
  await browser.close();
  server.close();
}
