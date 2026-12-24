from datetime import date

import pytest
from pydantic import ValidationError

from receipts.models import Item, Receipt, load_label


def test_label_roundtrip(tmp_path):
    receipt = Receipt(
        id="r1",
        store="מכולת",
        date=date(2026, 12, 1),
        items=[
            Item(
                name="חלב",
                qty=2,
                total_agorot=1420,
                category="מזון",
            )
        ],
        total_agorot=1420,
    )
    path = tmp_path / "r1.json"
    path.write_text(receipt.model_dump_json(), encoding="utf-8")

    assert load_label(path) == receipt


def test_unknown_category_rejected():
    with pytest.raises(ValidationError):
        Item(name="x", qty=1, total_agorot=1, category="שונות")


def test_unread_item_values_are_explicit_none():
    item = Item(name="x", qty=None, total_agorot=None, category="אחר")

    assert item.qty is None
    assert item.total_agorot is None


def test_item_values_are_required():
    with pytest.raises(ValidationError):
        Item(name="x", category="אחר")
