"""Spending insights. Every number is computed here, and every text is a fixed template."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from pydantic import BaseModel

from receipts.models import Receipt
from receipts.names import normalize

MIN_RECEIPTS_FOR_OUTLIER = 3
OUTLIER_RATIO = 2
# Names that do not identify a product. The last one stands for an unreadable name.
GENERIC_NAMES = {normalize(name) for name in ("כללי", "פריט כללי", "לא קריא")}
MONTHS = (
    "ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני",
    "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר",
)


class Insight(BaseModel):
    kind: str
    text: str
    numbers: list[float]  # percentages, ratios and prices in shekels, as in the text
    receipt_ids: list[str]  # the receipts that the numbers were computed from


class _DayPrice(BaseModel):
    """What one product cost in one store on one day."""

    product: str
    store: str
    day: date
    agorot: float  # per unit
    receipt_ids: list[str]


def insights(rs: list[Receipt], today: date) -> list[Insight]:
    prices = _prices(rs)
    return [
        *_monthly_changes(rs, today),
        *_price_increases(prices),
        *_store_comparisons(prices),
        *_outliers(rs),
    ]


def _monthly_changes(rs: list[Receipt], today: date) -> list[Insight]:
    """Compare the last finished month with the one before it, in each category."""
    last = _previous_month(today)
    before = _previous_month(last)
    spent: dict[tuple[str, date], int] = defaultdict(int)
    ids: dict[tuple[str, date], list[str]] = defaultdict(list)
    for r in rs:
        month = r.date and r.date.replace(day=1)
        if month not in (last, before):
            continue
        for item in r.items:
            if item.total_agorot is not None:
                key = (item.category, month)
                spent[key] += item.total_agorot
                if r.id not in ids[key]:
                    ids[key].append(r.id)

    found = []
    for category in sorted({category for category, _ in spent}):
        old, new = (category, before), (category, last)
        # An empty month has no percentage, and neither does one that is all refunds.
        if spent.get(old, 0) <= 0 or spent.get(new, 0) <= 0:
            continue
        percent = _percent_change(spent[old], spent[new])
        if percent == 0:
            continue
        verb = "עלתה" if percent > 0 else "ירדה"
        found.append(
            Insight(
                kind="monthly_change",
                text=f"ההוצאה על {category} {verb} ב-{abs(percent)}% "
                f"ב{_month_name(last)} לעומת {_month_name(before)}",
                numbers=[percent],
                receipt_ids=ids[old] + ids[new],
            )
        )
    return found


def _prices(rs: list[Receipt]) -> dict[str, dict[str, list[_DayPrice]]]:
    """Unit prices by product and then by store, from the oldest day to the newest."""
    purchases = defaultdict(list)
    for r in rs:
        store = normalize(r.store or "")
        if not store or r.date is None:
            continue
        for item in r.items:
            product = normalize(item.name)
            if not product or product in GENERIC_NAMES:
                continue
            if (item.total_agorot or 0) > 0 and (item.qty or 0) > 0:  # not a refund
                purchases[product, store, r.date].append((r, item))

    prices = defaultdict(lambda: defaultdict(list))
    for product, store, day in sorted(purchases):
        bought = purchases[product, store, day]
        receipt, item = bought[-1]
        prices[product][store].append(
            _DayPrice(
                product=item.name,
                store=receipt.store,
                day=day,
                agorot=sum(i.total_agorot for _, i in bought) / sum(i.qty for _, i in bought),
                receipt_ids=list(dict.fromkeys(r.id for r, _ in bought)),
            )
        )
    return prices


def _price_increases(prices: dict[str, dict[str, list[_DayPrice]]]) -> list[Insight]:
    """Compare the last two days on which a product was bought in the same store."""
    found = []
    for by_store in prices.values():
        for days in by_store.values():
            if len(days) < 2:
                continue
            old, new = days[-2:]
            percent = _percent_change(old.agorot, new.agorot)
            if percent <= 0:
                continue
            found.append(
                Insight(
                    kind="price_increase",
                    text=f"המחיר של {new.product} ב{new.store} עלה ב-{percent}%: "
                    f"מ-{_shekels(old.agorot)} ל-{_shekels(new.agorot)} ליחידה",
                    numbers=[percent, round(old.agorot / 100, 2), round(new.agorot / 100, 2)],
                    receipt_ids=old.receipt_ids + new.receipt_ids,
                )
            )
    return found


def _store_comparisons(prices: dict[str, dict[str, list[_DayPrice]]]) -> list[Insight]:
    """Compare the latest price in the cheapest and the most expensive store."""
    found = []
    for by_store in prices.values():
        latest = sorted((days[-1] for days in by_store.values()), key=lambda p: p.agorot)
        low, high = latest[0], latest[-1]
        percent = _percent_change(low.agorot, high.agorot)
        if percent == 0:
            continue
        found.append(
            Insight(
                kind="store_comparison",
                text=f"{low.product} עולה {_shekels(low.agorot)} ליחידה ב{low.store}, "
                f"לעומת {_shekels(high.agorot)} ב{high.store}: יקר יותר ב-{percent}%",
                numbers=[percent, round(low.agorot / 100, 2), round(high.agorot / 100, 2)],
                receipt_ids=low.receipt_ids + high.receipt_ids,
            )
        )
    return found


def _outliers(rs: list[Receipt]) -> list[Insight]:
    by_store = defaultdict(list)
    for r in rs:
        store = normalize(r.store or "")
        if store and (r.total_agorot or 0) > 0:  # a refund is not a usual purchase
            by_store[store].append(r)

    found = []
    for receipts in by_store.values():
        if len(receipts) < MIN_RECEIPTS_FOR_OUTLIER:
            continue
        usual = median(r.total_agorot for r in receipts)
        for r in receipts:
            if r.total_agorot <= OUTLIER_RATIO * usual:
                continue
            ratio = round(r.total_agorot / usual, 1)
            others = [other.id for other in receipts if other.id != r.id]
            found.append(
                Insight(
                    kind="outlier",
                    text=f"קנייה של {_shekels(r.total_agorot)} ב{r.store} "
                    f"גבוהה פי {ratio:g} מהקנייה הרגילה שם, {_shekels(usual)}",
                    numbers=[ratio, round(r.total_agorot / 100, 2), round(usual / 100, 2)],
                    receipt_ids=[r.id, *others],  # the unusual receipt comes first
                )
            )
    return found


def _previous_month(day: date) -> date:
    return (day.replace(day=1) - timedelta(days=1)).replace(day=1)


def _month_name(month: date) -> str:
    return f"{MONTHS[month.month - 1]} {month.year}"


def _percent_change(old: float, new: float) -> int:
    return round((new - old) / old * 100)


def _shekels(agorot: float) -> str:
    return f"{agorot / 100:,.2f} ₪"
