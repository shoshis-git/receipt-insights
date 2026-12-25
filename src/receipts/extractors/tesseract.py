import re
from datetime import date

from receipts.models import Item, Receipt

# Simple, general rules. This is the baseline that the vision model is compared to.
DIRECTION_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
DATE = re.compile(r"(?<!\d)(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?!\d)")
AMOUNT = re.compile(
    r"(?<![\d.,/])(-?)\s?₪?\s?(\d{1,3}(?:,\d{3})+\.\d{2}|\d+[.,]\d{2})(?![\d.,/%])\s?₪?(-?)"
)
QTY_TIMES_PRICE = re.compile(r"(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)")
BARCODE = re.compile(r"\d{7,}")
WORD = re.compile(r"[^\W\d_]{2,}")

VAT = r"מע.{0,2}מ"
TOTAL = re.compile(r"סה.{0,2}כ|סך הכל|לתשלום|\btotal\b", re.IGNORECASE)
TO_PAY = re.compile(r"לתשלום")
DISCOUNT = re.compile(r"הנח[הות]")
NOT_AN_ITEM = re.compile(rf"ביניים|{VAT}|מזומן|אשראי|עודף|שולם")


def parse_text(text: str, id: str) -> Receipt:
    """Build a receipt from OCR text. A value that was not recognized stays None."""
    lines = [DIRECTION_MARKS.sub("", line).strip() for line in text.splitlines()]
    totals = [n for n, line in enumerate(lines) if _is_total(line)]
    body = lines[: totals[0]] if totals else lines

    items = []
    discount_agorot = 0
    for line in body:
        amount = _last_amount(line)
        if amount is None or TOTAL.search(line) or NOT_AN_ITEM.search(line):
            continue
        if DISCOUNT.search(line):
            discount_agorot += abs(amount)
        elif name := _item_name(line):
            items.append(
                Item(name=name, qty=_qty(line), total_agorot=amount, category="אחר")
            )

    to_pay = [n for n in totals if TO_PAY.search(lines[n])]
    return Receipt(
        id=id,
        store=next((line for line in lines if WORD.search(line)), None),
        date=_first_date(text),
        items=items,
        discount_agorot=discount_agorot,
        total_agorot=_last_amount(lines[(to_pay or totals)[0]]) if totals else None,
    )


def _is_total(line: str) -> bool:
    if not TOTAL.search(line) or DISCOUNT.search(line) or _last_amount(line) is None:
        return False
    return not re.search(VAT, line) or "כולל" in line


def _last_amount(line: str) -> int | None:
    amounts = AMOUNT.findall(line)
    if not amounts:
        return None
    minus_before, number, minus_after = amounts[-1]
    agorot = int(re.sub(r"\D", "", number))
    return -agorot if minus_before or minus_after else agorot


def _first_date(text: str) -> date | None:
    for day, _, month, year in DATE.findall(text):
        try:
            return date(int(year) + (2000 if len(year) == 2 else 0), int(month), int(day))
        except ValueError:
            continue
    return None


def _qty(line: str) -> float | None:
    """Read "2 x 7.10" in either order. The price is the side with two decimals."""
    match = QTY_TIMES_PRICE.search(line)
    if match is None:
        return None
    not_prices = [n for n in match.groups() if not re.fullmatch(r"\d+\.\d{2}", n)]
    return float(not_prices[0]) if len(not_prices) == 1 else None


def _item_name(line: str) -> str | None:
    for pattern in (QTY_TIMES_PRICE, AMOUNT, BARCODE):
        line = pattern.sub(" ", line)
    name = " ".join(line.split()).strip(" -:|*.,")
    return name if WORD.search(name) else None
