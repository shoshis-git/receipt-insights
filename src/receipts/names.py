"""Comparing names of stores and products, which are printed in different ways."""
import re
from difflib import SequenceMatcher

QUOTES = re.compile("[\"'`´׳״‘’“”]")


def words(name: str) -> list[str]:
    """Split into words without punctuation. Quotes are part of a word: סה"כ is one."""
    return re.findall(r"[^\W_]+", QUOTES.sub("", name).casefold())


def normalize(name: str) -> str:
    """The name without spaces, punctuation and quotes."""
    return "".join(words(name))


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize(a), normalize(b), autojunk=False).ratio()
