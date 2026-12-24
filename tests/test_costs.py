import pytest

from receipts.extractors import costs
from receipts.extractors.costs import BudgetExceededError, CostLedger, load_price

pytestmark = pytest.mark.usefixtures("project")


def test_cost_counts_input_and_output_tokens():
    assert load_price("m").cost_usd(1000, 300) == pytest.approx(0.004)


def test_model_without_a_price_is_refused():
    with pytest.raises(ValueError, match="unknown"):
        load_price("unknown")


def test_default_model_has_a_price(monkeypatch):
    monkeypatch.undo()  # the real prices file
    price = load_price("gemini-3.5-flash-lite")
    assert price.input_usd_per_million > 0
    assert price.output_usd_per_million > 0


def test_spending_accumulates_across_runs():
    CostLedger().add("r1", "m", 10, 5, 0.25)
    CostLedger().add("r2", "m", 10, 5, 0.5)
    assert CostLedger().spent_usd() == pytest.approx(0.75)


def test_calls_are_allowed_until_the_limit_is_reached():
    ledger = CostLedger()
    ledger.require_budget()
    ledger.add("r1", "m", 10, 5, costs.BUDGET_USD - 0.01)
    ledger.require_budget()
    ledger.add("r1", "m", 10, 5, 0.01)
    with pytest.raises(BudgetExceededError):
        ledger.require_budget()


def test_budget_is_five_dollars():
    assert costs.BUDGET_USD == 5


def test_damaged_ledger_blocks_spending():
    ledger = CostLedger()
    ledger.add("r1", "m", 10, 5, 0.25)
    with costs.LEDGER_PATH.open("a", encoding="utf-8") as file:
        file.write("damaged\n")
    with pytest.raises(ValueError):
        ledger.require_budget()
