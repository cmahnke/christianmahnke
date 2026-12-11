#!/usr/bin/env python3
"""Rewrite the /MediaBox of every page to the exact target size.

Chrome's print pipeline quantizes paper sizes to a 1/300 inch grid, so the
printed MediaBox can be off by a fraction of a point (the committed
graph.pdf was 2382.999 pt, Chrome writes 2382.96 pt). pikepdf rewrites the
box exactly and rebuilds the xref, keeping the PDF valid.

Usage: fix-pdf-mediabox.py <pdf> <width-pt> <height-pt>
"""

import sys

import pikepdf


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    pdf_path, width, height = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        for page in pdf.pages:
            page.MediaBox = pikepdf.Array([0, 0, width, height])
        pdf.save(pdf_path)
    print(f"MediaBox set to {width}x{height} pt on {len(pdf.pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
