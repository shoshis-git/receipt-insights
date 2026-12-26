"""Compare saved results with the labels: python -m receipts.evaluate --split dev.

Reads files only and never calls the service. The printed table is meant for
reports/, so it has no names or amounts from the receipts.
"""
import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean

from pydantic import ValidationError

from receipts.checks import check
from receipts.extractors.base import RESULTS_DIR, Extraction
from receipts.models import Item, Receipt, load_label
from receipts.split import GROUPS, SplitError, load_split

LABELS_DIR = Path("data/labels")
METHODS = {"vlm": "מודל ראייה-שפה", "tesseract": "Tesseract"}
MIN_SIMILARITY = 0.8
QUOTES = re.compile("[\"'`´׳״‘’“”]")
NOT_RELEVANT = "לא רלוונטי"

MEASURES = {
    "total_acc": "סכום כולל",
    "date_acc": "תאריך",
    "store_acc": "חנות",
    "item_precision": "פריטים שהוחזרו ונכונים",
    "item_recall": "פריטים בקבלה שנקראו נכון",
    "category_acc": "קטגוריה, מתוך הפריטים הנכונים",
    "caught_errors": "טעויות שנתפסו",
    "false_alarms": "אזעקות שווא",
}


class EvaluationError(Exception):
    """A label or a result is missing or damaged."""


@dataclass(frozen=True)
class Scores:
    """Shares between 0 and 1. None means that there was nothing to measure."""

    total_acc: float | None
    date_acc: float | None
    store_acc: float | None
    item_precision: float | None
    item_recall: float | None
    category_acc: float | None
    caught_errors: float | None
    false_alarms: float | None
    counts: dict[str, tuple[int, int]]  # the two numbers behind each share


def score(
    preds: dict[str, Receipt | None],
    labels: dict[str, Receipt],
    flags: dict[str, list[str]],
) -> Scores:
    """Measure every labeled receipt. A missing or failed extraction is wrong."""
    totals = dates = stores = 0
    returned = printed = matched = categories = 0
    wrong = caught = correct = false_alarms = 0

    for id, label in labels.items():
        pred = preds.get(id)
        printed += len(label.items)
        is_correct = False
        if pred is not None:
            pairs = _match_items(pred.items, label.items)
            total_ok = pred.total_agorot == label.total_agorot
            date_ok = pred.date == label.date
            store_ok = _same_store(pred.store, label.store)
            totals += total_ok
            dates += date_ok
            stores += store_ok
            returned += len(pred.items)
            matched += len(pairs)
            categories += sum(p.category == t.category for p, t in pairs)
            items_ok = len(pairs) == len(pred.items) == len(label.items)
            is_correct = total_ok and date_ok and store_ok and items_ok
        flagged = bool(flags.get(id))
        if is_correct:
            correct += 1
            false_alarms += flagged
        else:
            wrong += 1
            caught += flagged

    counts = {
        "total_acc": (totals, len(labels)),
        "date_acc": (dates, len(labels)),
        "store_acc": (stores, len(labels)),
        "item_precision": (matched, returned),
        "item_recall": (matched, printed),
        "category_acc": (categories, matched),
        "caught_errors": (caught, wrong),
        "false_alarms": (false_alarms, correct),
    }
    shares = {name: part / whole if whole else None for name, (part, whole) in counts.items()}
    return Scores(**shares, counts=counts)


def _match_items(preds: list[Item], labels: list[Item]) -> list[tuple[Item, Item]]:
    """Pair equal items, each used once, starting from the most similar names."""
    candidates = []
    for p, pred in enumerate(preds):
        for t, label in enumerate(labels):
            if (pred.total_agorot, pred.qty) != (label.total_agorot, label.qty):
                continue
            similarity = _similarity(pred.name, label.name)
            if similarity >= MIN_SIMILARITY:
                candidates.append((-similarity, abs(p - t), p, t))

    pairs = []
    used_preds, used_labels = set(), set()
    for _, _, p, t in sorted(candidates):
        if p not in used_preds and t not in used_labels:
            used_preds.add(p)
            used_labels.add(t)
            pairs.append((preds[p], labels[t]))
    return pairs


def _same_store(pred: str | None, label: str | None) -> bool:
    if pred is None or label is None:
        return pred is label
    if _similarity(pred, label) >= MIN_SIMILARITY:
        return True
    a, b = _words(pred), _words(label)
    return _contains(a, b) or _contains(b, a)


def _contains(words: list[str], part: list[str]) -> bool:
    starts = range(len(words) - len(part) + 1)
    return bool(part) and any(words[n : n + len(part)] == part for n in starts)


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(
        None, "".join(_words(a)), "".join(_words(b)), autojunk=False
    ).ratio()


def _words(name: str) -> list[str]:
    """Split into words without punctuation. Quotes are part of a word: סה"כ is one."""
    return re.findall(r"[^\W_]+", QUOTES.sub("", name).casefold())


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m receipts.evaluate")
    parser.add_argument("--split", choices=GROUPS, required=True)
    args = parser.parse_args(argv)
    try:
        print(_report(args.split))
    except (SplitError, EvaluationError) as error:
        print(error)
        return 1
    return 0


def _report(group: str) -> str:
    split = load_split()
    for folder in (LABELS_DIR, *(RESULTS_DIR / method for method in METHODS)):
        split.require_listed(sorted(path.stem for path in folder.glob("*.json")))

    ids = split.group(group)
    labels = {id: _read(LABELS_DIR / f"{id}.json", load_label) for id in ids}
    unlabeled = [id for id, label in labels.items() if label is None]
    if unlabeled:
        raise EvaluationError(f"חסר תיוג ב-{LABELS_DIR.as_posix()}: {', '.join(unlabeled)}.")

    columns = [_column(method, labels) for method in METHODS]
    synthetic = sum(id in split.synthetic for id in ids)
    lines = [
        f"קבוצת {group}: {len(ids)} קבלות, מהן {synthetic} נוצרו במחשב.",
        "",
        f"| מדד | {' | '.join(METHODS.values())} |",
        "| --- |" + " --- |" * len(METHODS),
    ]
    for name in columns[0]:
        lines.append(f"| {name} | {' | '.join(column[name] for column in columns)} |")
    return "\n".join(lines)


def _column(method: str, labels: dict[str, Receipt]) -> dict[str, str]:
    """Every row of the table for one method."""
    results = {}
    for id in labels:
        result = _read(RESULTS_DIR / method / f"{id}.json", _load_extraction)
        if result is not None:
            results[id] = result
    preds = {id: result.receipt for id, result in results.items()}
    everything = list(preds.values())
    flags = {id: check(pred, everything, date.today()) for id, pred in preds.items()}
    counts = score(preds, labels, flags).counts

    column = {title: _share(*counts[name]) for name, title in MEASURES.items()}
    column["חילוצים שחסרים או נכשלו"] = _share(len(labels) - len(results), len(labels))
    if results:
        column["עלות ממוצעת לחילוץ"] = f"{mean(r.cost_usd for r in results.values()):.4f}$"
        column["זמן ממוצע לחילוץ"] = f"{mean(r.seconds for r in results.values()):.1f} שניות"
    else:
        column["עלות ממוצעת לחילוץ"] = column["זמן ממוצע לחילוץ"] = NOT_RELEVANT
    return column


def _share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.1%})" if whole else NOT_RELEVANT


def _load_extraction(path: Path) -> Extraction:
    return Extraction.model_validate_json(path.read_text(encoding="utf-8"))


def _read(path: Path, load):
    """Return None for a missing file. A damaged one is an error, not a failed reading."""
    try:
        return load(path)
    except FileNotFoundError:
        return None
    except (ValidationError, UnicodeDecodeError):
        # The original message quotes the receipt, so it is not shown.
        raise EvaluationError(f"הקובץ {path.as_posix()} לא תקין.") from None


if __name__ == "__main__":
    sys.exit(main())
