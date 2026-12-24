from datetime import date

from receipts.models import Receipt

TOLERANCE_AGOROT = 10
MAX_AGE_DAYS = 730


def check(r: Receipt, existing: list[Receipt], today: date) -> list[str]:
    """Return the codes of the problems found; an empty list means a valid receipt."""
    problems = []
    if _total_mismatch(r):
        problems.append("total_mismatch")
    if _missing_field(r):
        problems.append("missing_field")
    if r.date is not None and not 0 <= (today - r.date).days <= MAX_AGE_DAYS:
        problems.append("bad_date")
    if any(_is_duplicate(r, other) for other in existing):
        problems.append("duplicate")
    return problems


def _total_mismatch(r: Receipt) -> bool:
    prices = [item.total_agorot for item in r.items]
    if not prices or None in prices or r.total_agorot is None:
        return False  # Nothing to compare; reported as missing_field.
    return abs(sum(prices) - r.discount_agorot - r.total_agorot) > TOLERANCE_AGOROT


def _missing_field(r: Receipt) -> bool:
    return (
        not r.items
        or None in (r.store, r.date, r.total_agorot)
        or any(None in (item.qty, item.total_agorot) for item in r.items)
    )


def _is_duplicate(r: Receipt, other: Receipt) -> bool:
    key = (r.store, r.date, r.total_agorot)
    if r.id == other.id or None in key:
        return False  # The same receipt checked again, or too little to compare.
    return key == (other.store, other.date, other.total_agorot)
