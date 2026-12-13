---
name: inspect-pdf
description: Use when inspecting PDF files for layout errors and quality problems - overflowing or clipped text, blank pages, almost-empty or sparse pages, low-resolution images, broken or unresolved links, unembedded fonts, missing text layer, corrupt files, and metadata or conformance issues. Works on any PDF, including generated article PDFs in a docs/ output directory.
---

# Inspect PDFs

Read-only quality inspection for PDF files. Never modify the inspected files; fixes happen only after the findings are reported and confirmed.

1. **Scope before opening anything.** Establish the target set: explicit file paths from the request, a directory sweep, or a single file. A sweep covers only pipeline-generated article PDFs: under the output directory (here `docs/`, configurable via the generator's `--docs-dir`), files named `<slug>.pdf` with the stem matching the parent directory name, or `article.pdf` (legacy naming; the generator's `--pdf-name` flag switches between both, so a sweep must always cover both patterns). Everything else is out of scope even inside the output directory - copied source assets such as scans, slides, instruction sheets, or single figures, plus vendored library demos - and so are source trees (`content/`, `themes/`, `static/`), `Source Files/`, and stray root-level files. Never widen a sweep to every PDF in the repo; if a site's artifact convention is unclear, ask before sweeping. Inspection is strictly read-only - do not delete, rebuild, or overwrite anything in this step.

2. **Probe the toolkit, degrade gracefully.** Check what is available before relying on it:
   - `pymupdf` (import as `import pymupdf`; the legacy `fitz` alias is deprecated but common in older installs) for layout, images, links, fonts, and text.
   - `pikepdf` or `pypdf` for the information dictionary and custom metadata keys.
   - poppler binaries `pdfinfo`/`pdffonts` as a fallback if no Python library is installed.
   - `verapdf` and `ghostscript` (`gs`) are optional extras for conformance and rendering smoke tests - skip them silently when missing, note the omission in the report.

3. **Run the core inspection.** The snippet below is self-contained and has been validated against real article PDFs and a scanned photo-album book. It reports per file: unparseable/corrupt content, blank pages, text outside the page box, colliding text, low-resolution raster images, distorted image aspect ratios, unresolved links, unembedded fonts, almost-empty pages (under 40% of the page box covered by content, page 1 exempt), mid-page vertical gaps, micro text below ~4.5pt, inconsistent page geometry, near-blank renders on pages that pass the coverage check (catches white-on-white or otherwise invisible content), and a missing text layer. It is written flush-left so it can be saved and run as-is.

```python
import sys
from collections import Counter
from pathlib import Path

try:
    import pymupdf
except ImportError:
    import fitz as pymupdf  # legacy alias, deprecated but functional

DPI_THRESHOLD = 150      # raise to ~192 when the pipeline targets 192 dpi print output
OVERFLOW_TOLERANCE = 1.0 # points; absorbs rounding artifacts at page edges
EMPTY_AREA_THRESHOLD = 0.6 # flag pages with more than this empty fraction of the page box
RENDER_DPI = 36           # low-res render used only for the near-blank render check
RENDER_INK_FLOOR = 0.01   # below this ink fraction a page with content boxes renders ~empty
GRAY_BINS = bytes(v >> 4 for v in range(256))  # 16-bucket gray histogram
TEXT_OVERLAP_RATIO = 0.3 # both axes must overlap this fraction of the smaller word box
ASPECT_TOLERANCE = 0.05  # placed-vs-native image aspect deviation counted as distortion
MICRO_TEXT_PT = 4.5      # spans below this size are reported as micro text
MAX_INTERNAL_GAP = 0.4   # mid-page vertical gap larger than this share of the content span


def content_boxes(page, rect, images, drawings):
    """Visible content boxes clipped to the page box.

    Text counts at block level (few, conservative boxes); images and painted
    vector drawings at their placed rects. Off-page content never counts.
    """
    parts = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")]
    for img in images:
        try:
            parts.append(page.get_image_bbox(img))
        except Exception:
            continue
    for d in drawings:
        if d.get("type") not in ("f", "s", "fs"):
            continue  # clip-only or degenerate paths paint nothing
        fill_op = d.get("fill_opacity")
        stroke_op = d.get("stroke_opacity")
        if (fill_op is not None and fill_op <= 0) or (stroke_op is not None and stroke_op <= 0):
            continue  # fully transparent
        parts.append(pymupdf.Rect(d["rect"]))
    boxes = []
    for part in parts:
        part &= rect  # disjoint input yields the infinite rect, which must not count
        if not part.is_infinite and not part.is_empty:
            boxes.append(part)
    return boxes


def union_area(boxes):
    """Exact area of the union of axis-aligned rects via coordinate compression."""
    if not boxes:
        return 0.0
    xs = sorted({v for r in boxes for v in (r.x0, r.x1)})
    ys = sorted({v for r in boxes for v in (r.y0, r.y1)})
    xi = {v: i for i, v in enumerate(xs)}
    yi = {v: i for i, v in enumerate(ys)}
    grid = [[False] * (len(xs) - 1) for _ in range(len(ys) - 1)]
    for r in boxes:
        for iy in range(yi[r.y0], yi[r.y1]):
            row = grid[iy]
            for ix in range(xi[r.x0], xi[r.x1]):
                row[ix] = True
    covered = 0.0
    for iy, row in enumerate(grid):
        height = ys[iy + 1] - ys[iy]
        covered += height * sum(xs[ix + 1] - xs[ix] for ix, on in enumerate(row) if on)
    return covered


def max_internal_gap(boxes):
    """Largest vertical whitespace band strictly between content bands, in points."""
    merged = []
    for y0, y1 in sorted((r.y0, r.y1) for r in boxes):
        if merged and y0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], y1)
        else:
            merged.append([y0, y1])
    return max((merged[i + 1][0] - merged[i][1] for i in range(len(merged) - 1)), default=0.0)


def render_ink_fraction(page, dpi=RENDER_DPI):
    """Fraction of rendered pixels differing from the modal background gray."""
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    data = bytes(pix.samples).translate(GRAY_BINS)
    counts = {b: data.count(b) for b in set(data)}
    background = max(counts, key=counts.get)
    ink = sum(n for b, n in counts.items() if b != background)
    return ink / (pix.width * pix.height)


def check_pdf(path):
    """Return (errors, warnings) for one PDF. Strictly read-only."""
    errors, warnings = [], []
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        return [f"cannot open or parse: {exc}"], warnings
    try:
        for pno, page in enumerate(doc, 1):
            try:
                words = page.get_text("words")
                images = page.get_images(full=True)
                drawings = page.get_drawings()
            except Exception as exc:
                errors.append(f"p.{pno}: content parse failed: {exc}")
                continue
            if not words and not images and not drawings:
                errors.append(f"p.{pno}: blank page (no text, images, or drawings)")
            rect = page.rect  # already accounts for page rotation
            for x0, y0, x1, y1, word, *_ in words:
                inside = (
                    rect.x0 - OVERFLOW_TOLERANCE <= x0 and x1 <= rect.x1 + OVERFLOW_TOLERANCE
                    and rect.y0 - OVERFLOW_TOLERANCE <= y0 and y1 <= rect.y1 + OVERFLOW_TOLERANCE
                )
                if not inside:
                    warnings.append(
                        f"p.{pno}: text {word!r} outside page box "
                        f"{tuple(round(v, 1) for v in rect)}"
                    )
                    break  # one hit per page is enough to flag it
            overlaps = []
            ordered = sorted(words, key=lambda w: (w[1], w[0]))
            for i, wi in enumerate(ordered):
                if len(overlaps) >= 3:
                    break
                for wj in ordered[i + 1:]:
                    if wj[1] > wi[3]:  # sorted by y0: nothing further can reach wi vertically
                        break
                    if wj[5] == wi[5] and wj[6] == wi[6]:
                        continue  # PyMuPDF already merges overlaps within one line
                    ov_x = min(wi[2], wj[2]) - max(wi[0], wj[0])
                    ov_y = min(wi[3], wj[3]) - max(wi[1], wj[1])
                    if ov_x <= 0 or ov_y <= 0:
                        continue
                    if (
                        ov_x > TEXT_OVERLAP_RATIO * min(wi[2] - wi[0], wj[2] - wj[0])
                        and ov_y > TEXT_OVERLAP_RATIO * min(wi[3] - wi[1], wj[3] - wj[1])
                    ):
                        overlaps.append((wi[4], wj[4]))
                        if len(overlaps) >= 3:
                            break
            for a, b in overlaps:
                warnings.append(f"p.{pno}: colliding text {a!r} / {b!r}")
            for img in images:
                try:
                    bbox = page.get_image_bbox(img)
                except Exception:
                    continue
                if bbox.is_infinite or bbox.width <= 0 or bbox.height <= 0:
                    continue
                dpi = img[2] / (bbox.width / 72)  # pixel width vs placed width
                if dpi < DPI_THRESHOLD:
                    warnings.append(f"p.{pno}: image xref {img[0]} at ~{dpi:.0f} dpi (below {DPI_THRESHOLD})")
                native = img[2] / img[3] if img[3] else 0.0
                placed = bbox.width / bbox.height
                if native > 0 and abs(placed - native) / native > ASPECT_TOLERANCE:
                    warnings.append(
                        f"p.{pno}: image xref {img[0]} aspect {placed:.2f} vs native {native:.2f} "
                        "(stretched, squashed, or deliberately rotated?)"
                    )
            for link in page.get_links():
                uri = str(link.get("uri", ""))
                if "localhost" in uri or (uri.startswith("/") and not uri.startswith("//")):
                    errors.append(f"p.{pno}: unresolved link {uri!r}")
            if words or images or drawings:
                try:
                    boxes = content_boxes(page, rect, images, drawings)
                    area = rect.get_area()
                    coverage = min(union_area(boxes) / area, 1.0) if area > 0 else 1.0
                    if pno > 1 and coverage < 1.0 - EMPTY_AREA_THRESHOLD:
                        warnings.append(
                            f"p.{pno}: page is ~{1 - coverage:.0%} empty "
                            f"({coverage:.0%} covered; {len(words)} words, {len(images)} images)"
                        )
                    else:  # sparse pages are already reported; hunt layout bugs only on the rest
                        ink = render_ink_fraction(page)
                        if ink < RENDER_INK_FLOOR:
                            warnings.append(
                                f"p.{pno}: page renders ~empty ({ink:.1%} ink despite content "
                                "boxes; white-on-white or invisible content?)"
                            )
                        if pno > 1 and len(boxes) >= 2:  # covers legitimately gap between title and footer
                            span = max(r.y1 for r in boxes) - min(r.y0 for r in boxes)
                            gap = max_internal_gap(boxes)
                            if span > 0 and gap > MAX_INTERNAL_GAP * span:
                                warnings.append(
                                    f"p.{pno}: one vertical gap swallows ~{gap / span:.0%} of the "
                                    f"content span ({gap:.0f} of {span:.0f}pt; possible layout break)"
                                )
                        tiny = [
                            s
                            for b in page.get_text("dict")["blocks"]
                            if b["type"] == 0
                            for line in b["lines"]
                            for s in line["spans"]
                            if s["size"] < MICRO_TEXT_PT and s["text"].strip()
                        ]
                        if tiny:
                            warnings.append(
                                f"p.{pno}: {len(tiny)} text spans below {MICRO_TEXT_PT}pt, "
                                f"e.g. {tiny[0]['text'].strip()[:30]!r} at {tiny[0]['size']:.1f}pt"
                            )
                except Exception as exc:
                    warnings.append(f"p.{pno}: layout checks failed: {exc}")
        sizes = Counter((round(p.rect.width), round(p.rect.height)) for p in doc)
        if len(sizes) > 1:
            detail = ", ".join(f"{w}x{h}pt x{n}" for (w, h), n in sizes.most_common())
            warnings.append(f"mixed page geometry: {detail}")
        seen = set()
        for pno in range(doc.page_count):
            for f in doc.get_page_fonts(pno, full=True):
                if f[0] in seen:
                    continue
                seen.add(f[0])
                if f[2] == "Type3":
                    continue  # glyphs defined by drawing ops, no font program exists
                if not doc.extract_font(f[0])[3]:
                    errors.append(f"font {f[3]!r} (p.{pno + 1}) is not embedded")
        if not any(doc[i].get_text().strip() for i in range(doc.page_count)):
            warnings.append("no extractable text on any page (scanned-only or missing text layer?)")
    finally:
        doc.close()
    return errors, warnings


for path in sys.argv[1:]:
    errors, warnings = check_pdf(path)
    verdict = "FAIL" if errors else ("WARN" if warnings else "OK")
    print(f"{verdict} {path}")
    for line in errors + warnings:
        print(f"  {line}")
```

Note the pymupdf quirk handled above: `get_drawings()` entries carry `fill_opacity`/`stroke_opacity` keys set to `None` (not absent) when a path is unpainted in that mode, so `dict.get(key, 1)` defaults never apply - test for `None` explicitly or every page check crashes.

Run it over the scoped targets (`python3 check.py file1.pdf file2.pdf ...`). Keep stdout machine-readable: one verdict line per file, findings indented beneath it, human commentary on stderr only.

4. **Deep checks when asked or when the fast pass looks suspicious:**
   - PDF/A or structural conformance: `verapdf FILE.pdf` (~1s per file; parse the batch summary). Note that generators often label PDFs as PDF/A (`--pdfa`-style flags) without full conformance - veraPDF is the arbiter.
   - Rendering smoke test: `gs -o /dev/null -sDEVICE=nullpage FILE.pdf` surfaces content-stream errors poppler tolerates.
   - Metadata sanity via pikepdf: `Title`, `Author`, `Keywords` present and non-empty; custom keys such as `/DOI` (bare DOI) and `/URL` (resolver URL) when the pipeline writes them; no value wrapped in literal quote characters (a common template-escaping artifact).

5. **Interpret before reporting.** Separate hard errors from context-dependent warnings:
   - Hard errors: corrupt/unparseable files, blank pages, unresolved links (`localhost`, root-relative URIs that leaked from HTML), unembedded fonts (rendering varies per viewer), missing text layer in a document that claims to be text-based.
   - Warnings needing context: low-DPI images are fine for decorative textures but wrong for body figures - in a pipeline that renders at a known DPI (e.g. 192), a ~96 dpi image usually means the file predates a quality flag; overflow near the page edge can be intentional bleed; no text on page 1 is expected for cover-image-only first pages.
   - Almost-empty pages: dividers, part separators, and photo-album pages holding a small scan are sparse by design - judge by the reported covered/empty percentages. Coverage counts placed content boxes (text blocks, images, painted drawings), so a full-bleed scan or background fill reads as occupied even when mostly white; the separate render check runs on the remaining pages and catches covered-but-invisible content such as white-on-white text. Page 1 is exempt from the coverage check (cover convention).
   - Colliding text, gaps, and styling: stacked symbols or formulas can produce legitimate word-pair overlaps, and plate or pull-quote pages can carry deliberate whitespace - the reported word pairs and percentages tell you which. Micro text targets real sub-4.5pt type, not the 5-6pt folios and footers this corpus sets by design. Aspect distortion can also come from an intentionally rotated placement, and mixed page geometry from a deliberate landscape insert - treat both as prompts to look, not verdicts.
   - Never auto-fix. Suggest the follow-up (rebuild with the quality flag, check the source layout, re-run conformance) and let the user decide.

6. **Report with evidence.** Per file: page numbers plus the concrete measurements (word rects, dpi values, link URIs, font names), then a one-line verdict. Close with a cross-file summary (X ok, Y warnings, Z failed) so the user can decide what to regenerate first.

## Worked example

Sweeping the generated article PDFs under `docs/` in a blog repository: `docs/post/stop-microfilm-digitisation/article.pdf`, `docs/post/quantenkosmos-goettingen/article.pdf`, and `docs/post/streetart-shadow/article.pdf` came back clean (text, links, fonts, images all fine). Two files flagged WARN: `docs/en/post/3d-models/article.pdf` (two ~96 dpi images on page 2) and `docs/en/post/911tv-desktop/article.pdf` (~96 dpi image on page 3). Both files predate the introduction of 2x oversampling in the PDF build, so the fix was to regenerate them with the oversampling flag - no layout change needed, resolution only.

The almost-empty-page and render checks were validated in the same sweep over 433 in-repo PDFs (~2-3 min): coverage matched rendered ink within a few points on every sampled page (e.g. a photo plate page at 22.5% covered / 19.2% ink), so the sparse warnings reflect real layout, not measurement error. They flagged `output.pdf` p.3 (~82% empty) and the sparse divider and plate pages of the 344-page scanned `kleiderbuegel-2025.pdf` while passing its dense album pages; a pixel-ink-only variant was rejected because scanned pages read as ~10-20% ink despite being fully occupied by their placed images.

The geometric checks (colliding text, image aspect, page geometry, internal gaps, micro text) ran in the same sweep with zero crashes and zero hits on clean article pages: colliding text surfaced overlapping chart and map labels, micro text found 3.9pt chart tick labels (the corpus's 5-6pt folios and footers deliberately stay under the threshold), and page geometry exposed per-page trim variance in the scanned album. The gap check needed a page-1 exemption first - covers legitimately separate title and footer - before it reported zero mid-page gaps across the corpus.

Sweep scoping: those validation runs deliberately spanned every PDF in the repository - generated artifacts and copied source assets alike - to stress-test the checks. QA runs scope to the artifact set only: under `docs/`, `<slug>.pdf` matching its parent directory plus any legacy `article.pdf` (392 files here, no `article.pdf` currently). The colliding chart and map labels, micro tick labels, and trim-variance findings above come from source assets, not pipeline output. An artifact-only re-run over those 392 files (54 s) reports 295 WARN / 93 OK / 4 FAIL with zero crashes: 397 sparse-page warnings on plate and trailing pages, 55 colliding-text, 14 aspect, and 12 low-dpi findings, plus 8 unresolved-link errors that fail four files (`data-containers` and `mapproxy-as-wms-downloader`, German and English each) - genuine pipeline bugs.
