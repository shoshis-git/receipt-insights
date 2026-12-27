import pytest

from receipts.insights import Insight
from receipts.phrasing import phrase


@pytest.fixture
def insight_30():
    return Insight(
        kind="monthly_change",
        text="ההוצאה על מזון עלתה ב-30% בדצמבר 2026 לעומת נובמבר 2026",
        numbers=[30],
        receipt_ids=["nov", "dec"],
    )


@pytest.fixture
def price_insight():
    return Insight(
        kind="price_increase",
        text="המחיר של חלב 3% במכולת עלה ב-10%: מ-1,250.00 ₪ ל-1,375.00 ₪ ליחידה",
        numbers=[10, 1250, 1375],
        receipt_ids=["a", "b"],
    )


def test_default_is_the_template(insight_30):
    assert phrase(insight_30) == insight_30.text


def test_invented_number_falls_back_to_template(insight_30):
    assert phrase(insight_30, llm=lambda _: "עלייה של 45%") == insight_30.text


def test_phrasing_with_computed_numbers_is_used(insight_30):
    assert phrase(insight_30, llm=lambda _: " בדצמבר הוצאת 30% יותר על מזון\n") == (
        "בדצמבר הוצאת 30% יותר על מזון"
    )


def test_model_receives_only_the_template_text(insight_30):
    received = []
    phrase(insight_30, llm=lambda text: received.append(text) or "")
    assert received == [insight_30.text]


@pytest.mark.parametrize("answer", ["החלב עלה מ-1250 ל-1,375 ₪", "חלב 3% התייקר ב-10.0%"])
def test_same_number_may_be_written_differently(price_insight, answer):
    assert phrase(price_insight, llm=lambda _: answer) == answer


@pytest.mark.parametrize(
    "answer",
    ["", "  ", None, "עלייה של 10.5%", "עלייה של 10% ב-2 קניות", "מ-12.50 ₪", "עלייה של 1/3", "עלייה של ½"],
)
def test_empty_or_unsupported_answer_falls_back_to_template(price_insight, answer):
    assert phrase(price_insight, llm=lambda _: answer) == price_insight.text


def test_decrease_may_be_written_without_a_minus():
    i = Insight(kind="monthly_change", text="ירידה", numbers=[-20], receipt_ids=[])
    assert phrase(i, llm=lambda _: "ירידה של 20%") == "ירידה של 20%"
