"""Which receipts are for development and which are kept for the final test."""
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, ValidationError

SPLIT_PATH = Path("data/split.json")
GROUPS = ("dev", "test")


class SplitError(Exception):
    """data/split.json is missing or wrong, or does not list a receipt."""


class Split(BaseModel):
    dev: list[str]
    test: list[str]
    synthetic: list[str]  # made on a computer, so allowed only in dev

    def group(self, name: str) -> list[str]:
        return {"dev": self.dev, "test": self.test}[name]

    def require_listed(self, ids: Iterable[str]) -> None:
        unlisted = [id for id in ids if id not in self.dev and id not in self.test]
        if unlisted:
            raise SplitError(
                f"לא מופיעות ב-{SPLIT_PATH.as_posix()}: {', '.join(unlisted)}. "
                "יש להוסיף כל קבלה ל-dev או ל-test."
            )


def load_split() -> Split:
    name = SPLIT_PATH.as_posix()
    try:
        split = Split.model_validate_json(SPLIT_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SplitError(f"חסר הקובץ {name}, שמחלק את הקבלות ל-dev ול-test.") from error
    except (ValidationError, UnicodeDecodeError) as error:
        raise SplitError(f"הקובץ {name} לא תקין.") from error

    repeated = [id for id, n in Counter(split.dev + split.test).items() if n > 1]
    if repeated:
        raise SplitError(f"מופיעות יותר מפעם אחת ב-{name}: {', '.join(repeated)}.")
    misplaced = [id for id in split.synthetic if id not in split.dev]
    if misplaced:
        raise SplitError(
            f"מסומנות ב-{name} כ-synthetic, אבל לא נמצאות ב-dev: {', '.join(misplaced)}."
        )
    return split
