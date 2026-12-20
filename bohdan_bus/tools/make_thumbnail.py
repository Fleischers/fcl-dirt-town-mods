#!/usr/bin/env python3
"""
Creates a Dirt Town Forward Station / Steam Workshop thumbnail card (1280x720 JPG)
matching the community Workshop card aesthetic (warm cream border, rounded photo
frame, Ukrainian blue/yellow stripes & flag badge in the bottom-right corner).

Usage:
  python tools/make_thumbnail.py <source_image_path> [output_jpg_path]

Dirt Town automatically loads `<item.id>.jpg` from the mod folder
(here: `mod/bohdan_a092_yellow.jpg`).
"""

import pathlib
import sys
from PIL import Image, ImageDraw, ImageOps


def make_card(src_path, out_path, width=1280, height=720):
    cream = (242, 232, 208)
    ua_blue = (18, 92, 186)
    ua_yellow = (245, 206, 22)
    border_dark = (46, 42, 36)

    canvas = Image.new("RGB", (width, height), cream)
    draw = ImageDraw.Draw(canvas)

    # Rounded photo area inside the warm cream card border
    pad_x = 54
    pad_top = 46
    pad_bot = 112
    box_w = width - pad_x * 2
    box_h = height - pad_top - pad_bot
    radius = 26

    src = Image.open(src_path).convert("RGB")
    fitted = ImageOps.fit(src, (box_w, box_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))

    mask = Image.new("L", (box_w, box_h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((0, 0, box_w - 1, box_h - 1), radius=radius, fill=255)
    canvas.paste(fitted, (pad_x, pad_top), mask)

    # Subtle crisp outline around the photo
    draw.rounded_rectangle(
        (pad_x, pad_top, pad_x + box_w - 1, pad_top + box_h - 1),
        radius=radius,
        outline=border_dark,
        width=2,
    )

    # Ukrainian blue & yellow accent stripes across the bottom band
    flag_w = 136
    flag_h = 84
    flag_x1 = width - pad_x
    flag_x0 = flag_x1 - flag_w
    flag_y0 = height - pad_bot + 16
    flag_y1 = flag_y0 + flag_h

    stripe_x1 = flag_x0 - 22
    draw.rectangle((0, flag_y0 + 18, stripe_x1, flag_y0 + 34), fill=ua_blue)
    draw.rectangle((0, flag_y0 + 44, stripe_x1, flag_y0 + 60), fill=ua_yellow)

    # Right edge continuation stripes past the flag
    draw.rectangle((flag_x1 + 14, flag_y0 + 18, width, flag_y0 + 34), fill=ua_blue)
    draw.rectangle((flag_x1 + 14, flag_y0 + 44, width, flag_y0 + 60), fill=ua_yellow)

    # Ukrainian flag badge in the bottom-right corner
    mid_y = (flag_y0 + flag_y1) // 2
    draw.rectangle((flag_x0, flag_y0, flag_x1, mid_y), fill=ua_blue)
    draw.rectangle((flag_x0, mid_y, flag_x1, flag_y1), fill=ua_yellow)
    draw.rectangle((flag_x0, flag_y0, flag_x1, flag_y1), outline=border_dark, width=3)

    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "JPEG", quality=92, optimize=True)
    print(f"Wrote thumbnail {out_path} ({width}x{height}, {out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python tools/make_thumbnail.py <source_image> [output_jpg]")
        sys.exit(1)
    script_dir = pathlib.Path(__file__).resolve().parent
    default_out = script_dir.parent / "mod" / "bohdan_a092_yellow.jpg"
    out_p = pathlib.Path(sys.argv[2]) if len(sys.argv) >= 3 else default_out
    make_card(sys.argv[1], out_p)
