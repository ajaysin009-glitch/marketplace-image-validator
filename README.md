# marketplace-image-validator

Check a folder of product photos against the image rules of **Amazon India, Meesho and Flipkart** before you upload them, so a catalog does not come back rejected two days later.

Point it at a folder. It tells you which photo breaks which rule, and why.

```
$ python validate.py ./photos --marketplace amazon-in,meesho

[FAIL] jhumka-01.jpg  1500x1125  JPEG  0.4MB  bg RGB(255, 255, 255)
         Amazon India: WARN: Product fills about 50% of the frame; 85% is wanted. Crop in closer.
         Meesho: FAIL: Aspect ratio is 1.33:1 (1500x1125); expected 1:1, 3:4  (community figure, not published by the marketplace)

[FAIL] kurti-02.jpg  800x800  JPEG  0.2MB  bg RGB(246, 246, 248)
         Amazon India: WARN: Longest side is 800px; 1000px is wanted. 1000 px on the longest side is what turns on zoom.
         Amazon India: FAIL: Background looks like RGB(246, 246, 248); pure white is wanted (within 5 of RGB(255, 255, 255)).
         Meesho: FAIL: Longest side is 800px; 1000px is wanted.  (community figure, not published by the marketplace)

3 image(s) checked, 2 with at least one failure.
```

That second one is the case worth knowing about: a background that looks white on screen but measures 246, which Amazon rejects for a main image.

## Install

Python 3.9 or newer.

```bash
git clone https://github.com/ajaysin009-glitch/marketplace-image-validator.git
cd marketplace-image-validator
pip install -r requirements.txt
```

## Use

```bash
python validate.py ./photos                          # all three marketplaces
python validate.py ./photos -m amazon-in             # just one
python validate.py ./photos -m meesho,flipkart       # a couple
python validate.py photo.jpg                         # a single file
python validate.py ./photos --all                    # list passing photos too
python validate.py ./photos --json                   # machine-readable
```

Subfolders are included. The exit code is `1` when anything failed, so it drops into a script or a CI job as-is.

## What it checks

| Check | How |
|---|---|
| Pixel dimensions | Longest side against each marketplace's floor and ceiling |
| Aspect ratio | Measured against the allowed ratios, with a small tolerance |
| File size | Megabytes on disk |
| File format | JPEG / PNG / TIFF / GIF, and whether that marketplace accepts it |
| Animated frames | Multi-frame GIFs, which no marketplace accepts |
| Colour mode | Flags CMYK, which shifts colour on screen |
| Background colour | Averages a thin band around all four edges and reports the RGB |
| Background neutrality | Catches a light *tint* passing as "light grey" |
| Product fill | Bounding box of everything that is not background, as a share of the frame |

## What it does not check

Worth being straight about, because these are the rejection reasons a tool cannot settle:

- **Text, watermarks and logos on the image.** This needs OCR and gets it wrong often enough to be worse than useless. Check these by eye.
- **Whether the photo matches the product**, or whether the colour is true to life.
- **Models, props and lifestyle rules**, which differ by category and by slot.
- **Flipkart apparel**, which wants a light grey background with a soft shadow rather than white. The tool allows light grey for Flipkart, but it cannot tell apparel from anything else, so judge that one yourself.

A pass here means the pixels are in order. It does not promise the catalog is approved.

## The rules, and where they come from

All rules live in [`rules.json`](rules.json), one block per marketplace, each with its source and a confidence level. Nothing is hidden in the code.

| Marketplace | Longest side | Max side | Max file | Formats | Background | Confidence |
|---|---|---|---|---|---|---|
| **Amazon India** | 1000 px wanted, 500 px hard minimum | 10000 px | 10 MB | JPEG, PNG, TIFF, GIF | Pure white, RGB 255,255,255 | Official |
| **Flipkart** | 1000 px | — | — | JPEG | White or light grey | Community |
| **Meesho** | 1000 px | 5000 px | 5 MB | JPEG, PNG | White or light neutral | Community |

Meesho also wants a 1:1 square, or 3:4 for apparel. Amazon wants the product to fill 85% of the frame.

**Two things to know before you trust a number here.**

**Meesho does not publish its image limits.** Every Meesho figure above comes from seller guides, and those guides disagree with each other — the same page will say 400 px in one place and 1000 px in another. They are a reasonable target, not a rule. Check the note in your own supplier panel.

**Amazon's and Flipkart's own seller documentation sits behind a login.** The figures here were taken from marketplace integration documentation that cites them. Amazon's rules are stable and widely confirmed; Flipkart's are less so.

Every message the tool prints about a community figure says so, in the line itself. Nothing is dressed up as official when it is not.

**If a number does not match what your seller panel tells you, that is a bug.** Open an issue or send a pull request changing `rules.json` — the source field is there so a correction can be checked. Corrections from people with live seller accounts are the most useful contribution this project can get.

## Tests

```bash
python test_validate.py
```

Builds sample images with known faults — off-white background, 400 px, CMYK, 16:9, a product filling a third of the frame — and checks each one is caught. No test framework needed.

## Fixing what it flags

Wrong size, wrong ratio and oversized files are a resize away in any editor.

A background that is not white, or a photo that is too small to begin with, means reshooting or editing. If that is where you have landed, [SkillVistar](https://skillvistar.in) turns a phone photo into a clean catalog image in about 30 seconds and gives you 20 free credits to try it. Written by the same person as this tool, so treat it as the plug it is — the checks above work fine without it.

## Licence

MIT. Do what you like with it.
