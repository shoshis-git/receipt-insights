"""Showing values from receipts, and reading back what the user typed."""
import re

MONEY = re.compile(r"(-?)([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]{1,2}))?")
QUANTITY = re.compile(r"-?[0-9]+(\.[0-9]+)?")
MARKDOWN = re.compile(r"([\\`*_{}\[\]()#+!|$:~<>])")


def show_money(agorot: int | None) -> str:
    """1420 is shown as 14.20, computed in whole numbers."""
    if agorot is None:
        return ""
    shekels, rest = divmod(abs(agorot), 100)
    return f"{'-' if agorot < 0 else ''}{shekels}.{rest:02}"


def parse_money(text: str) -> int | None:
    """Read shekels into agorot without floats. An empty text is an unread value."""
    text = text.replace("₪", "").strip()
    if not text:
        return None
    match = MONEY.fullmatch(text)
    if match is None:
        raise ValueError(text)
    minus, shekels, rest = match.groups()
    agorot = int(shekels.replace(",", "")) * 100 + int((rest or "").ljust(2, "0"))
    return -agorot if minus else agorot


def show_quantity(qty: float | None) -> str:
    if qty is None:
        return ""
    return str(int(qty)) if qty == int(qty) else str(qty)


def parse_quantity(text: str) -> float | None:
    text = text.strip()
    if not text:
        return None
    if not QUANTITY.fullmatch(text):
        raise ValueError(text)
    return float(text)


def plain(text: str) -> str:
    """Escape a name from a receipt, so Streamlit does not read it as formatting."""
    return MARKDOWN.sub(r"\\\1", text)
