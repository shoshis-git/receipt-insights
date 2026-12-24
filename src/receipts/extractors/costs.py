import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

BUDGET_USD = 5.0
PRICES_PATH = Path(__file__).parents[1] / "prices.json"
LEDGER_PATH = Path("data/results/costs.jsonl")


class BudgetExceededError(Exception):
    """The spending limit was reached, so no further call is allowed."""


class UnknownPriceError(ValueError):
    """The model has no price, so its spending could not be tracked."""


class Price(BaseModel):
    input_usd_per_million: float
    output_usd_per_million: float

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens * self.input_usd_per_million
            + output_tokens * self.output_usd_per_million
        ) / 1_000_000


def load_price(model: str) -> Price:
    models = json.loads(PRICES_PATH.read_text(encoding="utf-8"))["models"]
    if model not in models:
        raise UnknownPriceError(f"אין מחיר למודל {model}. יש להוסיף אותו ל-{PRICES_PATH.name}.")
    return Price.model_validate(models[model])


class CostLedger:
    """A line per paid call, kept across runs. A damaged file blocks spending."""

    def spent_usd(self) -> float:
        if not LEDGER_PATH.exists():
            return 0.0
        lines = LEDGER_PATH.read_text(encoding="utf-8").splitlines()
        return sum(json.loads(line)["cost_usd"] for line in lines)

    def require_budget(self) -> None:
        spent = self.spent_usd()
        if spent >= BUDGET_USD:
            raise BudgetExceededError(
                f"נוצלו {spent:.2f}$ מתוך תקרה של {BUDGET_USD:.2f}$. לא נשלחה קריאה נוספת."
            )

    def add(
        self,
        receipt_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
    ) -> None:
        entry = {
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "receipt_id": receipt_id,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd,
        }
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER_PATH.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")
