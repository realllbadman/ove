"""Generate BLANK, watermarked COA *layout templates* (one per product).

These are design mockups only: every result, lot number, date and signature
field is left blank ("—"), and each page carries a large diagonal
"SAMPLE LAYOUT — NOT A CERTIFICATE" watermark. They are NOT certificates.

This script never links anything to a product. The storefront shows only the
real, lab-issued COAs the owner uploads in Admin → Products → COA.

Run:  python3 scripts/gen_sample_coa.py      (writes to static/coa/_layouts/)
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont



sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.seed_data import PRODUCTS_SEED  # noqa: E402

BRAND = os.getenv("BUSINESS_NAME", "OVEX Research")
OUT = os.path.join("static", "coa", "_layouts")
os.makedirs(OUT, exist_ok=True)

FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
INK = (4, 32, 29)
MUTED = (107, 133, 128)
INDIGO = (15, 118, 110)
PANEL = (240, 253, 250)
BORDER = (204, 237, 230)


def f(sz, bold=True):
    return ImageFont.truetype(FB if bold else FR, sz)


def vgrad(w, h, top, bot):
    g = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return g.resize((w, h))


def panel(d, box, title):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=12, fill=PANEL, outline=BORDER, width=1)
    d.rounded_rectangle([x0, y0, x1, y0 + 34], radius=12, fill=(204, 251, 241))
    d.rectangle([x0, y0 + 22, x1, y0 + 34], fill=(204, 251, 241))
    d.text((x0 + 16, y0 + 8), title, font=f(15), fill=INDIGO)


def row(d, y, cells, xs, fnt, fill=INK):
    for text, x in zip(cells, xs):
        d.text((x, y), text, font=fnt, fill=fill)


def make(slug, name, strength, form, storage):
    W, H = 900, 1200
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)

    # Every result / identifier is intentionally blank — this is a layout only.
    BLANK = "—"
    purity = water = related = lot = coa_no = an_date = retest = BLANK

    # header band
    img.paste(vgrad(W, 150, (11, 79, 73), (15, 118, 110)), (0, 0))
    d.text((40, 34), f"{BRAND.upper()} — QUALITY CONTROL", font=f(18), fill=(153, 246, 228))
    d.text((38, 58), "COA LAYOUT TEMPLATE", font=f(40), fill=(255, 255, 255))
    d.text((40, 112), f"COA No. {coa_no}   ·   Analysis date {an_date}",
           font=f(14), fill=(204, 251, 241))

    # meta panel
    panel(d, (40, 180, 860, 300), "REPORT")
    row(d, 226, ["Product:", name], [60, 200], f(14))
    row(d, 226, ["COA No:", coa_no], [520, 640], f(14))
    row(d, 254, ["Batch / Lot:", lot], [60, 200], f(14, False))
    row(d, 254, ["Issued:", an_date], [520, 640], f(14, False))

    # summary
    panel(d, (40, 320, 860, 452), "SAMPLE SUMMARY")
    row(d, 366, ["Identity:", BLANK], [60, 200], f(14, False))
    row(d, 366, ["Purity:", BLANK], [520, 640], f(14, False))
    row(d, 394, ["Appearance:", BLANK], [60, 200], f(14, False))
    row(d, 394, ["Net content:", strength or "—"], [520, 640], f(14, False))
    row(d, 422, ["Physical form:", form or "Lyophilized powder"], [60, 200], f(14, False))

    # analytical results table
    panel(d, (40, 472, 860, 690), "ANALYTICAL RESULTS")
    xs = [60, 340, 540, 720]
    row(d, 516, ["TEST", "METHOD", "SPECIFICATION", "RESULT"], xs, f(13), INDIGO)
    d.line([48, 540, 852, 540], fill=BORDER, width=1)
    results = [
        ("Identity", "LC-MS", "Conforms", BLANK),
        ("Purity (assay)", "HPLC-UV", "≥ 99.0%", BLANK),
        ("Water / Moisture", "Karl Fischer", "≤ 8.0%", BLANK),
        ("Related substances", "HPLC", "≤ 2.0%", BLANK),
    ]
    yy = 552
    for r in results:
        row(d, yy, list(r), xs, f(13, False))
        yy += 32

    # storage + certification
    panel(d, (40, 710, 860, 812), "STORAGE & HANDLING")
    row(d, 756, ["Storage:", storage or "Store at -20°C"], [60, 200], f(14, False))
    row(d, 784, ["Handling:", "Protect from light and moisture."], [60, 200], f(14, False))

    panel(d, (40, 832, 860, 964), "CERTIFICATION")
    row(d, 878, ["Testing laboratory:", BLANK], [60, 260], f(14, False))
    row(d, 906, ["Analyst:", BLANK], [60, 260], f(14, False))
    row(d, 906, ["Authorized by (QA):", BLANK], [480, 700], f(14, False))
    row(d, 934, ["Date of analysis:", f"{an_date}   ·   Retest: {retest}"], [60, 260], f(14, False))

    # footer note (discreet + honest)
    disc = ("LAYOUT TEMPLATE ONLY — NOT A CERTIFICATE OF ANALYSIS. No testing was performed "
            "and no results are stated. Only a lab-issued COA may be shown to customers. "
            "All products are supplied for in vitro laboratory research use only; "
            "not for human or veterinary use, consumption, or application.")
    yy = 1000
    words, line = disc.split(), ""
    for w in words:
        if d.textlength((line + " " + w).strip(), font=f(12, False)) < 820:
            line = (line + " " + w).strip()
        else:
            d.text((40, yy), line, font=f(12, False), fill=MUTED); yy += 20; line = w
    if line:
        d.text((40, yy), line, font=f(12, False), fill=MUTED)

    # big diagonal watermark so this can never pass as a real certificate
    wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wm)
    for i, txt in enumerate(["SAMPLE LAYOUT", "NOT A CERTIFICATE"]):
        fw = wd.textlength(txt, font=f(84))
        wd.text(((W - fw) / 2, H / 2 - 110 + i * 120), txt, font=f(84), fill=(225, 29, 72, 70))
    wm = wm.rotate(32, resample=Image.BICUBIC)
    img = Image.alpha_composite(img.convert("RGBA"), wm).convert("RGB")

    img.save(os.path.join(OUT, f"layout-{slug}.png"))


def main():
    n = 0
    for p in PRODUCTS_SEED:
        strength = (p.get("variants") or [{}])[0].get("strength", "")
        make(p["slug"], p["name"], strength, p.get("form"), p.get("storage"))
        n += 1
    print(f"generated {n} blank COA layout templates in {OUT}/ (not linked to any product)")


if __name__ == "__main__":
    main()
