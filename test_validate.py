#!/usr/bin/env python3
"""Self-check: build sample images with known faults and confirm each is caught.

Run it with:  python test_validate.py
No test framework needed.
"""

import json
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

import validate

RULES = json.loads(Path(__file__).with_name("rules.json").read_text())["marketplaces"]


def make(path, size=(1200, 1200), bg=(255, 255, 255), product_frac=0.9, fmt="JPEG", mode="RGB"):
    """A plain square 'product' on a background, sized as a share of the frame."""
    img = Image.new("RGB", size, bg)
    w, h = size
    pw, ph = int(w * product_frac), int(h * product_frac)
    left, top = (w - pw) // 2, (h - ph) // 2
    ImageDraw.Draw(img).rectangle([left, top, left + pw, top + ph], fill=(40, 70, 160))
    if mode != "RGB":
        img = img.convert(mode)
    img.save(path, fmt)
    return Path(path)


def messages(path, market_key):
    facts = validate.measure(Path(path))
    return [m for _, m in validate.check(facts, RULES[market_key])]


def levels(path, market_key):
    facts = validate.measure(Path(path))
    return [l for l, _ in validate.check(facts, RULES[market_key])]


def main():
    tmp = Path(tempfile.mkdtemp())
    failures = []

    def expect(name, condition, detail=""):
        if condition:
            print(f"  pass  {name}")
        else:
            print(f"  FAIL  {name}  {detail}")
            failures.append(name)

    print("Amazon India")
    good = make(tmp / "good.jpg")
    expect("a clean 1200px white-background photo passes",
           validate.FAIL not in levels(good, "amazon-in"), levels(good, "amazon-in"))

    small = make(tmp / "small.jpg", size=(400, 400))
    expect("400px is rejected as below the hard minimum",
           validate.FAIL in levels(small, "amazon-in"))

    midsize = make(tmp / "mid.jpg", size=(700, 700))
    expect("700px warns about losing zoom but is not a failure",
           levels(midsize, "amazon-in").count(validate.WARN) >= 1
           and validate.FAIL not in levels(midsize, "amazon-in"))

    offwhite = make(tmp / "offwhite.jpg", bg=(241, 241, 243))
    expect("an off-white background is rejected",
           any("Background looks like" in m for m in messages(offwhite, "amazon-in")))

    grey = make(tmp / "grey.jpg", bg=(210, 210, 210))
    expect("a light grey background is rejected by Amazon",
           any("Background looks like" in m for m in messages(grey, "amazon-in")))

    tiny_product = make(tmp / "tiny.jpg", product_frac=0.35)
    expect("a product filling only ~35% of the frame is flagged",
           any("fills about" in m for m in messages(tiny_product, "amazon-in")))

    cmyk = make(tmp / "cmyk.jpg", mode="CMYK")
    expect("a CMYK file is rejected",
           any("Colour mode is CMYK" in m for m in messages(cmyk, "amazon-in")))

    print("\nFlipkart")
    png = make(tmp / "shot.png", fmt="PNG")
    expect("PNG is rejected (Flipkart takes JPEG only)",
           any("Format is PNG" in m for m in messages(png, "flipkart")))
    expect("the same PNG is fine for Meesho",
           not any("Format is PNG" in m for m in messages(png, "meesho")))
    expect("light grey passes Flipkart's wider tolerance",
           not any("Background looks like" in m for m in messages(grey, "flipkart")))

    print("\nMeesho")
    wide = make(tmp / "wide.jpg", size=(1600, 900))
    expect("a 16:9 image fails the 1:1 / 3:4 ratio rule",
           any("Aspect ratio" in m for m in messages(wide, "meesho")))

    portrait = make(tmp / "portrait.jpg", size=(1200, 1600))
    expect("a 3:4 portrait passes the ratio rule",
           not any("Aspect ratio" in m for m in messages(portrait, "meesho")))

    huge = make(tmp / "huge.jpg", size=(6000, 6000))
    expect("6000px exceeds Meesho's 5000px maximum",
           any("maximum is 5000px" in m for m in messages(huge, "meesho")))

    print("\nCommunity labelling")
    expect("Meesho messages say the figure is not published by the marketplace",
           all("community figure" in m for m in messages(wide, "meesho")))
    expect("Amazon's official rules carry no community label",
           not any("community figure" in m for m in messages(small, "amazon-in")))

    print("\nEnd to end")
    code = validate.main([str(tmp), "--marketplace", "amazon-in"])
    expect("the CLI exits non-zero when something fails", code == 1, f"exit={code}")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
