from datetime import date

import pytest

from receipts.insights import insights
from receipts.models import Item, Receipt

T = date(2027, 1, 15)
NOV, DEC = date(2026, 11, 5), date(2026, 12, 5)


def item(total=1000, name="חלב", qty=1, category="מזון"):
    return Item(name=name, qty=qty, total_agorot=total, category=category)


def make(id, day, *items, store="מכולת", **changes):
    total = sum(i.total_agorot or 0 for i in items)
    fields = {"items": list(items), "total_agorot": total, **changes}
    return Receipt(id=id, store=store, date=day, **fields)


def find(kind, rs, today=T):
    return [i for i in insights(rs, today) if i.kind == kind]


def kinds(rs):
    return {i.kind for i in insights(rs, T)}


@pytest.fixture
def nov_100_dec_130():
    return [make("nov", NOV, item(10000)), make("dec", DEC, item(13000))]


@pytest.fixture
def receipts_with_all_kinds():
    return [
        make("n1", NOV, item(1000)),
        make("d1", DEC, item(1100)),
        make("d2", date(2026, 12, 10), item(1500), store="סופר"),
        make("d3", date(2026, 12, 20), item(5000, "לחם")),
    ]


# monthly_change


def test_monthly_change(nov_100_dec_130):
    (i,) = find("monthly_change", nov_100_dec_130)
    assert i.numbers == [30]
    assert set(i.receipt_ids) == {"nov", "dec"}
    assert i.text == "ההוצאה על מזון עלתה ב-30% בדצמבר 2026 לעומת נובמבר 2026"


def test_monthly_decrease():
    (i,) = find("monthly_change", [make("a", NOV, item(1000)), make("b", DEC, item(800))])
    assert i.numbers == [-20]
    assert "ירדה ב-20%" in i.text


def test_no_change_without_previous_month(nov_100_dec_130):
    assert find("monthly_change", nov_100_dec_130[1:]) == []


def test_no_change_when_the_last_month_is_empty(nov_100_dec_130):
    assert find("monthly_change", nov_100_dec_130[:1]) == []


def test_empty_month_is_not_skipped_over():
    rs = [make("oct", date(2026, 10, 5), item()), make("dec", DEC, item(1300))]
    assert find("monthly_change", rs) == []


def test_unfinished_month_is_not_compared():
    rs = [
        make("oct", date(2026, 10, 5), item(1000)),
        make("nov", NOV, item(1500)),
        make("dec", DEC, item(100)),
    ]
    (i,) = find("monthly_change", rs, today=date(2026, 12, 31))
    assert (i.numbers, set(i.receipt_ids)) == ([50], {"oct", "nov"})
    (i,) = find("monthly_change", rs, today=date(2027, 1, 1))
    assert set(i.receipt_ids) == {"nov", "dec"}


def test_monthly_change_is_per_category():
    rs = [
        make("nov", NOV, item(1000), item(500, category="בית"), item(700, category="ביגוד")),
        make("dec", DEC, item(1000), item(1000, category="בית"), item(300, category="תחבורה")),
    ]
    # Food did not change; clothing and transport are each missing in one month.
    (i,) = find("monthly_change", rs)
    assert (i.numbers, "בית" in i.text) == ([100], True)


def test_refund_reduces_the_monthly_spending():
    rs = [make("nov", NOV, item(1000)), make("dec", DEC, item(2000)), make("ref", DEC, item(-500))]
    (i,) = find("monthly_change", rs)
    assert (i.numbers, set(i.receipt_ids)) == ([50], {"nov", "dec", "ref"})


def test_month_with_more_refunds_than_purchases_has_no_percentage():
    rs = [make("nov", NOV, item(-1000)), make("dec", DEC, item(2000))]
    assert find("monthly_change", rs) == []


# price_increase


def test_price_increase_compares_unit_prices():
    rs = [make("a", NOV, item(1420, qty=2)), make("b", DEC, item(2343, qty=3))]
    (i,) = find("price_increase", rs)
    assert i.numbers == [10, 7.1, 7.81]
    assert i.receipt_ids == ["a", "b"]
    assert all(part in i.text for part in ["חלב", "מכולת", "10%", "7.10 ₪", "7.81 ₪"])


@pytest.mark.parametrize("later", [1000, 900, 1001])
def test_same_or_lower_price_is_not_an_increase(later):
    rs = [make("a", NOV, item(1000)), make("b", DEC, item(later))]
    assert find("price_increase", rs) == []


def test_price_increase_uses_the_last_two_purchase_days_in_any_order():
    rs = [
        make("c", date(2026, 12, 9), item(1320)),
        make("a", NOV, item(500)),
        make("b", DEC, item(1200)),
    ]
    (i,) = find("price_increase", rs)
    assert (i.numbers[0], i.receipt_ids) == (10, ["b", "c"])


def test_product_and_store_names_ignore_punctuation_and_spaces():
    rs = [
        make("a", NOV, item(1000, 'קמח "מלא"'), store="רמי-לוי"),
        make("b", DEC, item(1100, "קמח  מלא"), store="רמי לוי"),
    ]
    assert find("price_increase", rs)[0].receipt_ids == ["a", "b"]


def test_similar_products_are_not_compared():
    rs = [make("a", NOV, item(1000, "חלב תנובה 1%")), make("b", DEC, item(1500, "חלב תנובה 3%"))]
    assert find("price_increase", rs) == []


def test_refund_is_not_a_price():
    rs = [make("a", NOV, item(-1000)), make("b", DEC, item(1000)), make("c", T, item(0))]
    assert find("price_increase", rs) == []


# store_comparison


def test_store_comparison_uses_the_latest_price_in_each_store():
    rs = [
        make("old", NOV, item(400)),
        make("a", DEC, item(1000)),
        make("b", DEC, item(1200), store="סופר"),
        make("c", DEC, item(1250), store="ירקן"),
    ]
    (i,) = find("store_comparison", rs)
    assert i.numbers == [25, 10, 12.5]
    assert i.receipt_ids == ["a", "c"]
    assert all(part in i.text for part in ["חלב", "מכולת", "ירקן", "25%"])


def test_equal_prices_are_not_a_comparison():
    rs = [make("a", DEC, item()), make("b", DEC, item(), store="סופר")]
    assert find("store_comparison", rs) == []


# outlier


def test_outlier_is_more_than_twice_the_median():
    rs = [make("a", NOV, item(1000)), make("b", DEC, item(1000)), make("c", DEC, item(2001))]
    (i,) = find("outlier", rs)
    assert i.numbers == [2, 20.01, 10]
    assert i.receipt_ids[0] == "c"
    assert set(i.receipt_ids) == {"a", "b", "c"}
    rs[2].total_agorot = 2000
    assert find("outlier", rs) == []


def test_outlier_needs_three_purchases_in_the_same_store():
    rs = [
        make("a", NOV, item(100)),
        make("b", DEC, item(9000)),
        make("c", DEC, item(100), store="סופר"),
        make("refund", DEC, item(-100)),
        make("unread", DEC, item(100), total_agorot=None),
    ]
    assert find("outlier", rs) == []


# Incomplete receipts


def test_unpriced_item_does_not_change_insights(receipts_with_all_kinds):
    expected = insights(receipts_with_all_kinds, T)
    assert {x.kind for x in expected} == {
        "monthly_change", "price_increase", "store_comparison", "outlier"}
    with_unpriced = [
        r.model_copy(update={"items": r.items + [
            r.items[0].model_copy(update={"total_agorot": None})]})
        for r in receipts_with_all_kinds]
    assert insights(with_unpriced, T) == expected


@pytest.mark.parametrize("qty", [None, 0])
def test_item_without_qty_is_excluded_from_price_insights(receipts_with_all_kinds, qty):
    without_qty = [
        r.model_copy(update={"items": [
            i.model_copy(update={"qty": qty}) for i in r.items]})
        for r in receipts_with_all_kinds]
    assert kinds(without_qty) == {"monthly_change", "outlier"}


@pytest.mark.parametrize("name", ["כללי", "פריט כללי", " פריט-כללי ", "לא קריא", "?"])
def test_generic_item_is_excluded_from_price_insights(receipts_with_all_kinds, name):
    generic = [
        r.model_copy(update={"items": [
            i.model_copy(update={"name": name}) for i in r.items]})
        for r in receipts_with_all_kinds]
    assert kinds(generic) == {"monthly_change", "outlier"}


def test_receipt_without_store_or_date_is_used_only_where_possible(receipts_with_all_kinds):
    no_store = [r.model_copy(update={"store": None}) for r in receipts_with_all_kinds]
    assert kinds(no_store) == {"monthly_change"}
    no_date = [r.model_copy(update={"date": None}) for r in receipts_with_all_kinds]
    assert kinds(no_date) == {"outlier"}


def test_no_receipts():
    assert insights([], T) == []
