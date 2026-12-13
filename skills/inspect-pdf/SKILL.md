---
name: inspect-pdf
description: Use when inspecting PDF files for layout errors and quality problems - overflowing or clipped text, blank pages, almost-empty or sparse pages, low-resolution images, broken or unresolved links, unembedded fonts, missing text layer, corrupt files, and metadata or conformance issues. Works on any PDF, including generated article PDFs in a docs/ output directory.
---

# Inspect PDFs

Read-only quality inspection for PDF files. Never modify the inspected files; fixes happen only after the findings are reported and confirmed.

1. **Scope before opening anything.** Establish the target set: explicit file paths from the request, a directory sweep (for generated sites this is typically `**/article.pdf` plus `<slug>.pdf` under the output directory, e.g. `docs/`), or a single file. Inspection is strictly read-only - do not delete, rebuild, or overwrite anything in this step.

2. **Probe the toolkit, degrade gracefully.** Check what is available before relying on it:
   - `pymupdf` (import as `import pymupdf`; the legacy `fitz` alias is deprecated but common in older installs) for layout, images, links, fonts, and text.
   - `pikepdf` or `pypdf` for the information dictionary and custom metadata keys.
   - poppler binaries `pdfinfo`/`pdffonts` as a fallback if no Python library is installed.
   - `verapdf` and `ghostscript` (`gs`) are optional extras for conformance and rendering smoke tests - skip them silently when missing, note the omission in the report.

3. **Run the core inspection.** The snippet below is self-contained and has been validated against real article PDFs and a scanned photo-album book. It reports per file: unparseable/corrupt content, blank pages, text outside the page box, low-resolution raster images, unresolved links, unembedded fonts, almost-empty pages (under 40% of the page box covered by content, page 1 exempt), near-blank renders on pages that pass the coverage check (catches white-on-white or otherwise invisible content), and a missing text layer. It is written flush-left so it can be saved and run as-is.

```python
import sys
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


def content_coverage(page, rect, images, drawings):
    """Fraction of the page box occupied by the union of visible content boxes.

    Text counts at block level (few, conservative boxes); images and painted
    vector drawings at their placed rects, all clipped to the page box so
    off-page content never counts.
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
    area = rect.get_area()
    return 1.0 if area <= 0 else min(covered / area, 1.0)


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
            for img in images:
                try:
                    bbox = page.get_image_bbox(img)
                except Exception:
                    continue
                if bbox.is_infinite or bbox.width <= 0:
                    continue
                dpi = img[2] / (bbox.width / 72)  # pixel width vs placed width
                if dpi < DPI_THRESHOLD:
                    warnings.append(f"p.{pno}: image xref {img[0]} at ~{dpi:.0f} dpi (below {DPI_THRESHOLD})")
            for link in page.get_links():
                uri = str(link.get("uri", ""))
                if "localhost" in uri or (uri.startswith("/") and not uri.startswith("//")):
                    errors.append(f"p.{pno}: unresolved link {uri!r}")
            if words or images or drawings:
                try:
                    coverage = content_coverage(page, rect, images, drawings)
                    if pno > 1 and coverage < 1.0 - EMPTY_AREA_THRESHOLD:
                        warnings.append(
                            f"p.{pno}: page is ~{1 - coverage:.0%} empty "
                            f"({coverage:.0%} covered; {len(words)} words, {len(images)} images)"
                        )
                    else:  # sparse pages are already reported; hunt invisible content only on the rest
                        ink = render_ink_fraction(page)
                        if ink < RENDER_INK_FLOOR:
                            warnings.append(
                                f"p.{pno}: page renders ~empty ({ink:.1%} ink despite content "
                                "boxes; white-on-white or invisible content?)"
                            )
                except Exception as exc:
                    warnings.append(f"p.{pno}: coverage/render check failed: {exc}")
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
   - Never auto-fix. Suggest the follow-up (rebuild with the quality flag, check the source layout, re-run conformance) and let the user decide.

6. **Report with evidence.** Per file: page numbers plus the concrete measurements (word rects, dpi values, link URIs, font names), then a one-line verdict. Close with a cross-file summary (X ok, Y warnings, Z failed) so the user can decide what to regenerate first.

## Worked example

Sweeping the generated article PDFs under `docs/` in a blog repository: `docs/post/stop-microfilm-digitisation/article.pdf`, `docs/post/quantenkosmos-goettingen/article.pdf`, and `docs/post/streetart-shadow/article.pdf` came back clean (text, links, fonts, images all fine). Two files flagged WARN: `docs/en/post/3d-models/article.pdf` (two ~96 dpi images on page 2) and `docs/en/post/911tv-desktop/article.pdf` (~96 dpi image on page 3). Both files predate the introduction of 2x oversampling in the PDF build, so the fix was to regenerate them with the oversampling flag - no layout change needed, resolution only.

The almost-empty-page and render checks were validated in the same sweep over 433 in-repo PDFs (~2 min): coverage matched rendered ink within a few points on every sampled page (e.g. a photo plate page at 22.5% covered / 19.2% ink), so the sparse warnings reflect real layout, not measurement error. They flagged `output.pdf` p.3 (~82% empty) and the sparse divider and plate pages of the 344-page scanned `kleiderbuegel-2025.pdf` while passing its dense album pages; a pixel-ink-only variant was rejected because scanned pages read as ~10-20% ink despite being fully occupied by their placed images.
