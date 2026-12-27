import pytest

from receipts.ui.values import (
    parse_money,
    parse_quantity,
    plain,
    show_money,
    show_quantity,
)


@pytest.mark.parametrize(
    "agorot, text",
    [(1420, "14.20"), (5, "0.05"), (0, "0.00"), (-710, "-7.10"), (-5, "-0.05"), (125000, "1250.00"), (None, "")],
)
def test_money_is_shown_in_shekels_and_read_back(agorot, text):
    assert show_money(agorot) == text
    assert parse_money(text) == agorot


@pytest.mark.parametrize(
    "text, agorot",
    [("7", 700), ("7.1", 710), (" 7.10 ₪ ", 710), ("1,250.00", 125000), ("0.29", 29), ("1.15", 115),
     ("90071992547409.93", 9007199254740993), ("", None), ("  ", None)],
)
def test_money_is_read_exactly(text, agorot):
    assert parse_money(text) == agorot


@pytest.mark.parametrize("text", ["abc", "7.105", "7,10", "7.", "1 2", "--7", "1,25.00", "٧"])
def test_unclear_money_is_an_error(text):
    with pytest.raises(ValueError):
        parse_money(text)


@pytest.mark.parametrize("qty, text", [(1, "1"), (0.355, "0.355"), (1234567, "1234567"), (-1, "-1"), (None, "")])
def test_quantity_is_shown_and_read_back(qty, text):
    assert show_quantity(qty) == text
    assert parse_quantity(text) == qty


@pytest.mark.parametrize("text", ["x", "1,5", "nan", "1e3"])
def test_unclear_quantity_is_an_error(text):
    with pytest.raises(ValueError):
        parse_quantity(text)


def test_names_are_not_read_as_formatting():
    assert plain("**חלב** :red[x] $5$") == r"\*\*חלב\*\* \:red\[x\] \$5\$"
