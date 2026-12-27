"""Creates the demo: ten invented receipts, their images and the saved results.

Run from the project folder: python demo/generate.py
The stores, products, prices and personal details are invented. The images pass through
the same crop and redaction as real photos. The results are written here and not by a
model, with two problems on purpose: a misread price and a total that cannot be read.
"""
import argparse
import json
import re
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from receipts.image_prep import _find_receipt, prepare
from receipts.models import Item, Receipt
from receipts.redact import redact

DEMO = Path(__file__).parent
MISREAD, SMUDGED = "demo-09", "demo-10"
GROCERY, MARKET = "מכולת הדמיון", "סופר לדוגמה"
FOOD, CLEANING, HOME, CLOTHES, TRAVEL = "מזון", "ניקיון", "בית", "ביגוד", "תחבורה"

# store, date, items (name, quantity, price of the line in agorot, category), discount
PRINTED = [
    (GROCERY, date(2026, 9, 6), [("חלב 3%", 2, 1420, FOOD), ("לחם אחיד", 1, 890, FOOD), ("ביצים", 1, 1390, FOOD)], 0),
    (MARKET, date(2026, 9, 14), [("חלב 3%", 1, 650, FOOD), ("תפוחים", 1.5, 1335, FOOD), ("סבון כלים", 1, 1290, CLEANING)], 0),
    ("הבית הבדוי", date(2026, 9, 22), [("אגרטל", 1, 5990, HOME), ("נרות", 2, 2400, HOME)], 0),
    (GROCERY, date(2026, 10, 5), [("חלב 3%", 2, 1580, FOOD), ("לחם אחיד", 1, 890, FOOD), ("גבינה לבנה", 1, 650, FOOD)], 100),
    (MARKET, date(2026, 10, 12), [("תפוחים", 2, 1980, FOOD), ("אורז", 1, 990, FOOD), ("סבון כלים", 1, 1490, CLEANING), ("נייר סופג", 1, 2190, CLEANING)], 0),
    ("בגדי כאילו", date(2026, 10, 20), [("חולצה", 2, 9980, CLOTHES)], 0),
    (GROCERY, date(2026, 11, 3), [("חלב 3%", 1, 840, FOOD), ("לחם אחיד", 1, 950, FOOD), ("קפה שחור", 1, 1490, FOOD)], 0),
    (MARKET, date(2026, 11, 11), [("חלב 3%", 3, 2040, FOOD), ("תפוחים", 2, 1980, FOOD), ("אורז", 4, 3960, FOOD), ("שמן זית", 2, 6980, FOOD), ("אבקת כביסה", 1, 3490, CLEANING), ("נייר סופג", 2, 4380, CLEANING)], 0),
    (GROCERY, date(2026, 11, 18), [("לחם אחיד", 1, 950, FOOD), ("חלב 3%", 2, 1680, FOOD), ("דבש", 1, 2490, FOOD)], 0),
    ("נסיעות כאילו", date(2026, 11, 24), [("נסיעה בעיר", 2, 1600, TRAVEL), ("חניה", 1, 2200, TRAVEL)], 0),
]
PERSONAL = ["לקוח: ישראל לדוגמה", "טלפון: 050-0000000", "חבר מועדון: 000000", "כרטיס: 0000"]


def printed() -> list[Receipt]:
    """What is printed on the receipts."""
    return [
        Receipt(
            id=f"demo-{n:02}",
            store=store,
            date=day,
            items=[Item(name=i[0], qty=i[1], total_agorot=i[2], category=i[3]) for i in items],
            discount_agorot=discount,
            total_agorot=sum(i[2] for i in items) - discount,
        )
        for n, (store, day, items, discount) in enumerate(PRINTED, start=1)
    ]


def extracted() -> list[Receipt]:
    """The saved results, with the two problems."""
    receipts = {r.id: r for r in printed()}
    receipts[MISREAD].items[-1].total_agorot = 2190  # printed as 24.90
    receipts[SMUDGED].total_agorot = None
    return list(receipts.values())


def visual(text: str) -> str:
    """Order the letters for drawing from left to right. Numbers keep their direction."""
    parts = re.findall(r"[0-9][0-9.,/%*-]*|[^0-9]+", text)
    return "".join(p if p[0].isdigit() else p[::-1] for p in reversed(parts))


def draw(receipt: Receipt, font_path: str) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Return a photo of the receipt on a dark table, and the box of the personal details."""
    def font(size):
        # The basic layout is the same on every computer, with or without libraqm.
        return ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.BASIC)

    width, height = 620, 640 + 46 * len(receipt.items)
    paper = Image.new("RGB", (width, height), (246, 244, 238))
    pen = ImageDraw.Draw(paper)
    ink = (45, 45, 50)

    def row(y, right, left="", size=28):
        pen.text((width - 45, y), visual(right), font=font(size), fill=ink, anchor="ra")
        pen.text((45, y), left, font=font(size), fill=ink, anchor="la")

    pen.text((width / 2, 35), visual(receipt.store), font=font(46), fill=ink, anchor="ma")
    pen.text((width / 2, 95), visual("קבלה בדויה להדגמה"), font=font(22), fill=ink, anchor="ma")
    row(140, "תאריך", f"{receipt.date:%d/%m/%Y}")
    for n, line in enumerate(PERSONAL):
        row(190 + 38 * n, line, size=26)
    y = 355
    pen.line((45, y, width - 45, y), fill=ink, width=2)
    for item in receipt.items:
        y += 46
        name = item.name if item.qty == 1 else f"{item.name}  x  {item.qty:g}"
        row(y - 28, name, f"{item.total_agorot / 100:.2f}")
    y += 30
    pen.line((45, y, width - 45, y), fill=ink, width=2)
    if receipt.discount_agorot:
        row(y + 15, "הנחה", f"-{receipt.discount_agorot / 100:.2f}")
    row(y + 60, 'סה"כ לתשלום', f"{receipt.total_agorot / 100:.2f}", size=36)
    pen.text((width / 2, y + 150), visual("תודה ולהתראות"), font=font(24), fill=ink, anchor="ma")
    if receipt.id == SMUDGED:
        area = (30, y + 48, 250, y + 112)
        smear = paper.crop(area).filter(ImageFilter.GaussianBlur(16))
        paper.paste(Image.blend(smear, Image.new("RGB", smear.size, (150, 120, 90)), 0.45), area)

    left, top = 90, 80
    photo = Image.new("RGB", (width + 2 * left, height + 2 * top), (58, 46, 40))
    photo.paste(paper, (left, top))
    noise = np.random.default_rng(int(receipt.id[-2:])).normal(0, 3, (photo.height, photo.width, 1))
    photo = Image.fromarray((np.asarray(photo) + noise).clip(0, 255).astype(np.uint8))
    return photo, (left + 40, top + 184, left + width - 40, top + 340)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", default="C:/Windows/Fonts/arial.ttf", help="a font with Hebrew")
    args = parser.parse_args()
    for receipt in printed():
        photo, box = draw(receipt, args.font)
        path = DEMO / "photo.png"
        photo.save(path)
        crop = _find_receipt(photo)
        assert crop is not None
        x, y = crop[:2]
        moved = (box[0] - x, box[1] - y, box[2] - x, box[3] - y)
        redact(prepare(path), [moved], DEMO / "images" / f"{receipt.id}.jpg")
        path.unlink()
        if receipt.id == MISREAD:
            photo.save(DEMO / "before.jpg", quality=85)
    results = [receipt.model_dump(mode="json") for receipt in extracted()]
    text = json.dumps(results, ensure_ascii=False, indent=2)
    (DEMO / "receipts.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
