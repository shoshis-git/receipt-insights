import re
from collections.abc import Callable
from decimal import Decimal

from receipts.insights import Insight

NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def phrase(i: Insight, llm: Callable[[str], str | None] | None = None) -> str:
    """Return the fixed template, or the model's wording when llm is given.

    By default nothing leaves the computer. With llm, the template text is sent to
    it, and an answer with a number that was not computed is replaced by the template.
    """
    if llm is None:
        return i.text
    answer = (llm(i.text) or "").strip()
    computed = _numbers(i.text) | {abs(Decimal(str(n))) for n in i.numbers}
    if not answer or not _numbers(answer) <= computed or _has_other_numerals(answer):
        return i.text
    return answer


def _numbers(text: str) -> set[Decimal]:
    return {Decimal(number.replace(",", "")) for number in NUMBER.findall(text)}


def _has_other_numerals(text: str) -> bool:
    """Signs such as ½, which are numbers but not digits."""
    return any(c.isnumeric() and not c.isdecimal() for c in text)
