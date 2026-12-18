#!/usr/bin/env python3
"""Check product photos against Amazon India, Meesho and Flipkart image rules.

Reads the rules from rules.json so you can correct them without touching this file.
Reports only what can be measured from the pixels; it does not read text or judge
whether the photo is attractive. See README.md for what is deliberately not checked.
"""

import argparse
import json
import os
import sys
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageOps
except ImportError:
    sys.exit("Pillow is missing. Install it with:  pip install -r requirements.txt")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".webp", ".bmp"}
FAIL, WARN, OK = "FAIL", "WARN", "OK"

# How far a pixel may sit from pure white and still count as background when
# measuring how much of the frame the product fills.
PRODUCT_EDGE_THRESHOLD = 18


def human_mb(num_bytes):
    return num_bytes / (1024 * 1024)


def measure(path):
    """Read one image and return the facts the rules are checked against."""
    facts = {"file": str(path), "name": path.name, "size_mb": human_mb(path.stat().st_size)}
    with Image.open(path) as img:
        facts["format"] = img.format
        facts["mode"] = img.mode
        facts["width"], facts["height"] = img.size
        facts["frames"] = getattr(img, "n_frames", 1)

        rgb = img.convert("RGB")
        facts.update(_edge_stats(rgb))
        facts["product_fill_pct"] = _product_fill_pct(rgb)

    w, h = facts["width"], facts["height"]
    facts["longest_side"] = max(w, h)
    facts["shortest_side"] = min(w, h)
    facts["ratio"] = w / h if h else 0
    return facts


def _edge_stats(rgb):
    """Average colour of the border band, and how much of it is near-white.

    The border is used as a stand-in for the background: on a correct catalog
    photo the product sits in the middle and never touches the frame.
    """
    w, h = rgb.size
    band = max(2, min(w, h) // 50)
    strips = [
        rgb.crop((0, 0, w, band)),            # top
        rgb.crop((0, h - band, w, h)),        # bottom
        rgb.crop((0, 0, band, h)),            # left
        rgb.crop((w - band, 0, w, h)),        # right
    ]
    raw = b"".join(strip.tobytes() for strip in strips)   # 3 bytes per pixel, RGB
    total = len(raw) // 3
    if not total:
        return {"edge_rgb": (0, 0, 0), "edge_white_pct": 0.0}

    sums = [0, 0, 0]
    near_white = 0
    for i in range(0, total * 3, 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        sums[0] += r
        sums[1] += g
        sums[2] += b
        if r >= 250 and g >= 250 and b >= 250:
            near_white += 1
    return {
        "edge_rgb": tuple(s // total for s in sums),
        "edge_white_pct": 100.0 * near_white / total,
    }


def _product_fill_pct(rgb):
    """How much of the frame the product spans, as a percentage.

    Everything that differs from white is treated as product; the result is the
    larger of its width and height as a share of the frame. Width and height are
    used rather than area because a tall, narrow product can still fill a frame
    correctly. On a dark or busy background this measures the background instead,
    so the caller only reports it when the edges look light.
    """
    white = Image.new("RGB", rgb.size, (255, 255, 255))
    diff = ImageChops.difference(rgb, white).convert("L")
    mask = diff.point(lambda v: 255 if v > PRODUCT_EDGE_THRESHOLD else 0)
    box = mask.getbbox()
    if not box:
        return 0.0
    left, top, right, bottom = box
    return 100.0 * max((right - left) / rgb.width, (bottom - top) / rgb.height)


def _rule(rules, key):
    return rules.get(key)


def check(facts, market):
    """Return a list of (level, message) for one image against one marketplace."""
    rules = market["rules"]
    out = []

    def add(level, msg, rule=None):
        if rule and rule.get("confidence") == "community":
            msg += "  (community figure, not published by the marketplace)"
        out.append((level, msg))

    fmt = _rule(rules, "formats")
    if fmt and facts["format"] not in fmt["value"]:
        add(FAIL, f"Format is {facts['format']}; allowed: {', '.join(fmt['value'])}", fmt)

    anim = _rule(rules, "animated_allowed")
    if anim and not anim["value"] and facts["frames"] > 1:
        add(FAIL, f"Animated image ({facts['frames']} frames); only still images are accepted", anim)

    modes = _rule(rules, "colour_modes")
    if modes and facts["mode"] not in modes["value"]:
        extra = " CMYK shifts colour on screen; save as RGB." if facts["mode"] == "CMYK" else ""
        add(FAIL, f"Colour mode is {facts['mode']}; expected {' or '.join(modes['value'])}.{extra}", modes)

    hard = _rule(rules, "hard_min_longest_side")
    soft = _rule(rules, "min_longest_side")
    if hard and facts["longest_side"] < hard["value"]:
        add(FAIL, f"Longest side is {facts['longest_side']}px; the minimum is {hard['value']}px", hard)
    elif soft and facts["longest_side"] < soft["value"]:
        level = WARN if hard else FAIL
        note = f" {soft['note']}" if soft.get("note") else ""
        add(level, f"Longest side is {facts['longest_side']}px; {soft['value']}px is wanted.{note}", soft)

    mx = _rule(rules, "max_any_side")
    if mx and facts["longest_side"] > mx["value"]:
        add(FAIL, f"Longest side is {facts['longest_side']}px; the maximum is {mx['value']}px", mx)

    mb = _rule(rules, "max_file_size_mb")
    if mb and facts["size_mb"] > mb["value"]:
        add(FAIL, f"File is {facts['size_mb']:.1f} MB; the limit is {mb['value']} MB", mb)

    ratios = _rule(rules, "aspect_ratios")
    if ratios:
        tol = ratios.get("tolerance", 0.02)
        wanted = [(a, b) for a, b in ratios["value"]]
        if not any(abs(facts["ratio"] - a / b) <= tol for a, b in wanted):
            names = ", ".join(f"{a}:{b}" for a, b in wanted)
            add(FAIL, f"Aspect ratio is {facts['ratio']:.2f}:1 ({facts['width']}x{facts['height']}); "
                      f"expected {names}", ratios)

    bg = _rule(rules, "background")
    if bg:
        got = facts["edge_rgb"]
        wanted = bg["value"].replace("_", " ")
        if "rgb" in bg:
            # An exact colour is required, so measure the distance from it.
            want = tuple(bg["rgb"])
            tol = bg.get("tolerance", 5)
            if max(abs(g - w) for g, w in zip(got, want)) > tol:
                add(FAIL, f"Background looks like RGB{got}; {wanted} is wanted "
                          f"(within {tol} of RGB{want}). {bg.get('note', '')}".strip(), bg)
            elif facts["edge_white_pct"] < 95:
                add(WARN, f"Background averages RGB{got} but only {facts['edge_white_pct']:.0f}% of "
                          f"the border is pure white; something may be touching the frame", bg)
        else:
            # A range is allowed, so check it is light enough and grey rather than tinted.
            floor = bg.get("min_brightness", 190)
            spread_limit = bg.get("max_channel_spread", 18)
            spread = max(got) - min(got)
            if min(got) < floor:
                add(FAIL, f"Background looks like RGB{got}, too dark; {wanted} is wanted "
                          f"(no channel below {floor}). {bg.get('note', '')}".strip(), bg)
            elif spread > spread_limit:
                add(FAIL, f"Background looks like RGB{got}, a tinted colour rather than "
                          f"{wanted} (channels differ by {spread}, limit {spread_limit})", bg)

    fill = _rule(rules, "min_product_fill_pct")
    if fill:
        light = max(facts["edge_rgb"]) >= 200
        if not light:
            add(WARN, "Could not measure how much of the frame the product fills, because the "
                      "background is not light")
        elif facts["product_fill_pct"] < fill["value"]:
            add(WARN, f"Product fills about {facts['product_fill_pct']:.0f}% of the frame; "
                      f"{fill['value']}% is wanted. Crop in closer.", fill)

    return out


def report_text(results, show_ok):
    lines = []
    failed = 0
    for facts, per_market in results:
        worst = OK
        for issues in per_market.values():
            for level, _ in issues:
                if level == FAIL:
                    worst = FAIL
                elif level == WARN and worst == OK:
                    worst = WARN
        if worst == FAIL:
            failed += 1
        if worst == OK and not show_ok:
            continue

        mark = {OK: "ok  ", WARN: "warn", FAIL: "FAIL"}[worst]
        lines.append(f"[{mark}] {facts['name']}  "
                     f"{facts['width']}x{facts['height']}  {facts['format']}  "
                     f"{facts['size_mb']:.1f}MB  bg RGB{facts['edge_rgb']}")
        for market_name, issues in per_market.items():
            for level, msg in issues:
                lines.append(f"         {market_name}: {level}: {msg}")
        lines.append("")
    return lines, failed


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Check product photos against Amazon India, Meesho and Flipkart image rules.")
    ap.add_argument("path", help="An image file, or a folder of images")
    ap.add_argument("-m", "--marketplace", default="all",
                    help="amazon-in, meesho, flipkart, or all (default: all)")
    ap.add_argument("--rules", default=None, help="Path to rules.json")
    ap.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    ap.add_argument("--all", action="store_true", dest="show_ok",
                    help="List passing images too")
    args = ap.parse_args(argv)

    rules_path = Path(args.rules) if args.rules else Path(__file__).with_name("rules.json")
    if not rules_path.exists():
        sys.exit(f"Rules file not found: {rules_path}")
    data = json.loads(rules_path.read_text(encoding=\"utf-8\"))
    all_markets = data["marketplaces"]

    if args.marketplace == "all":
        chosen = all_markets
    else:
        keys = [k.strip() for k in args.marketplace.split(",")]
        unknown = [k for k in keys if k not in all_markets]
        if unknown:
            sys.exit(f"Unknown marketplace(s): {', '.join(unknown)}. "
                     f"Available: {', '.join(all_markets)}")
        chosen = {k: all_markets[k] for k in keys}

    root = Path(args.path)
    if root.is_dir():
        files = sorted(p for p in root.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES)
    elif root.exists():
        files = [root]
    else:
        sys.exit(f"Not found: {root}")
    if not files:
        sys.exit(f"No images found in {root}")

    results = []
    for path in files:
        try:
            facts = measure(path)
        except Exception as exc:                       # a corrupt file should not stop the run
            results.append(({"name": path.name, "file": str(path), "error": str(exc),
                             "width": 0, "height": 0, "format": "?", "size_mb": 0.0,
                             "edge_rgb": (0, 0, 0)},
                            {"file": [(FAIL, f"Could not read the image: {exc}")]}))
            continue
        results.append((facts, {m["name"]: check(facts, m) for m in chosen.values()}))

    if args.json:
        print(json.dumps([{"image": f, "issues": {k: [{"level": l, "message": m} for l, m in v]
                                                  for k, v in r.items()}}
                          for f, r in results], indent=2, default=str))
        return 0

    lines, failed = report_text(results, args.show_ok)
    print("\n".join(lines) if lines else "Every image passed.\n")
    print(f"{len(files)} image(s) checked, {failed} with at least one failure.")
    if failed:
        print("\nFix backgrounds and resolution in 30 seconds: https://skillvistar.in")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
