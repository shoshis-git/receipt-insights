from datetime import date, timedelta

import pytest

from receipts.checks import check
from receipts.models import Item, Receipt

T = date(2026, 12, 23)


def make(items, total, id="r1", store="מכולת", date=date(2026, 12, 1), discount=0):
    return Receipt(
        id=id,
        store=store,
        date=date,
        items=[
            Item(name=f"פריט {n}", qty=1, total_agorot=price, category="מזון")
            for n, price in enumerate(items, 1)
        ],
        discount_agorot=discount,
        total_agorot=total,
    )


def test_discount_and_tolerance():
    assert check(make(items=[1250, 890], discount=100, total=2040), [], T) == []
    assert check(make(items=[1250, 890], discount=100, total=2050), [], T) == []
    assert check(make(items=[1250, 890], discount=100, total=2051), [], T) == [
        "total_mismatch"
    ]


def test_items_above_total_are_a_mismatch():
    assert check(make(items=[500], total=489), [], T) == ["total_mismatch"]


def test_missing_total_is_flagged():
    assert check(make(items=[500], total=None), [], T) == ["missing_field"]


@pytest.mark.parametrize("field", ["store", "date"])
def test_missing_store_or_date_is_flagged(field):
    assert check(make(items=[500], total=500, **{field: None}), [], T) == [
        "missing_field"
    ]


def test_missing_item_price_skips_total_comparison():
    r = make(items=[500], total=500)
    r.items[0].total_agorot = None
    assert check(r, [], T) == ["missing_field"]


def test_missing_qty_is_flagged_and_total_is_still_compared():
    r = make(items=[500], total=900)
    r.items[0].qty = None
    assert check(r, [], T) == ["total_mismatch", "missing_field"]


def test_receipt_without_items_skips_total_comparison():
    assert check(make(items=[], total=8550), [], T) == ["missing_field"]


def test_refund_is_valid():
    assert check(make(items=[-500], total=-500), [], T) == []


def test_future_date():
    r = make(items=[500], total=500, date=date(2027, 1, 1))
    assert check(r, [], T) == ["bad_date"]


def test_receipt_older_than_two_years_is_flagged():
    r = make(items=[500], total=500, date=date(2006, 12, 1))
    assert check(r, [], T) == ["bad_date"]


def test_receipt_from_last_year_is_valid():
    r = make(items=[500], total=500, date=date(2025, 12, 1))
    assert check(r, [], T) == []


@pytest.mark.parametrize("age, expected", [(730, []), (731, ["bad_date"])])
def test_oldest_accepted_date(age, expected):
    r = make(items=[500], total=500, date=T - timedelta(days=age))
    assert check(r, [], T) == expected


def test_receipt_from_today_is_valid():
    assert check(make(items=[500], total=500, date=T), [], T) == []


def test_same_store_date_total_is_duplicate():
    a = make(id="a", items=[500], total=500)
    b = make(id="b", items=[500], total=500)
    assert check(b, [a], T) == ["duplicate"]


@pytest.mark.parametrize(
    "change", [{"store": "ירקן"}, {"date": date(2026, 12, 2)}, {"total": 505}]
)
def test_receipt_that_differs_in_one_field_is_not_duplicate(change):
    a = make(id="a", items=[500], total=500)
    b = make(**{"id": "b", "items": [500], "total": 500, **change})
    assert check(b, [a], T) == []


def test_receipt_is_not_a_duplicate_of_itself():
    r = make(id="a", items=[500], total=500)
    assert check(r, [r], T) == []


def test_unread_values_do_not_make_a_duplicate():
    a = make(id="a", items=[500], total=500, store=None)
    b = make(id="b", items=[500], total=500, store=None)
    assert check(b, [a], T) == ["missing_field"]
