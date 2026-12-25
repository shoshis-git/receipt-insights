from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class Item(BaseModel):
    name: str
    qty: float | None
    total_agorot: int | None
    category: Literal["מזון", "ניקיון", "בית", "ביגוד", "תחבורה", "שירותים", "אחר"]


class Receipt(BaseModel):
    id: str
    store: str | None
    date: date | None
    items: list[Item]
    discount_agorot: int = 0
    total_agorot: int | None


def load_label(path: Path) -> Receipt:
    return Receipt.model_validate_json(path.read_text(encoding="utf-8"))
