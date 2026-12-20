#!/usr/bin/env python3
"""Create a classic Impact-font meme from the screenshot."""

from PIL import Image, ImageDraw, ImageFont

SOURCE = "screenshot_3712s.jpg"
OUTPUT = "meme_3712s.jpg"
FONT_PATH = "/System/Library/Fonts/Supplemental/Impact.ttf"

TOP_TEXT = "Das tritt… nach meiner Kenntnis…"
BOTTOM_TEXT = "ist das sofort."

MARGIN = 10
BOTTOM_MARGIN = 30
STROKE = 3


def load_font(size):
    return ImageFont.truetype(FONT_PATH, size)


def wrap_text(text, font, max_width, draw):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def fit_font(text, max_width, draw, max_lines, start_size):
    size = start_size
    while size > 10:
        font = load_font(size)
        lines = wrap_text(text, font, max_width, draw)
        if len(lines) <= max_lines:
            return font, lines
        size -= 2
    return load_font(size), wrap_text(text, load_font(size), max_width, draw)


def draw_block(draw, lines, font, width, height, top):
    boxes = [draw.textbbox((0, 0), line, font=font, stroke_width=STROKE) for line in lines]
    line_height = max(box[3] - box[1] for box in boxes)
    total_height = sum(box[3] - box[1] for box in boxes)
    y = MARGIN if top else height - total_height - BOTTOM_MARGIN
    for line, box in zip(lines, boxes):
        text_width = box[2] - box[0]
        x = (width - text_width) / 2 - box[0]
        draw.text(
            (x, y),
            line,
            font=font,
            fill="white",
            stroke_width=STROKE,
            stroke_fill="black",
        )
        y += line_height


def main():
    img = Image.open(SOURCE).convert("RGB")
    draw = ImageDraw.Draw(img)
    width = img.width

    max_width = width - 2 * MARGIN
    start_size = max(20, width // 10)

    top_font, top_lines = fit_font(TOP_TEXT, max_width, draw, 1, start_size)
    bottom_font, bottom_lines = fit_font(BOTTOM_TEXT, max_width, draw, 2, start_size)

    draw_block(draw, top_lines, top_font, width, img.height, top=True)
    draw_block(draw, bottom_lines, bottom_font, width, img.height, top=False)

    img.save(OUTPUT, quality=95)
    print(f"Saved {OUTPUT} ({img.width}x{img.height})")
    print(f"Top: {top_lines}  Bottom: {bottom_lines}")


if __name__ == "__main__":
    main()
