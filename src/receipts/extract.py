"""Extract redacted receipts: python -m receipts.extract r1, or --all."""
import argparse
import sys
from datetime import date
from pathlib import Path

from receipts.checks import check
from receipts.extractors.base import Extraction, ExtractionError, Extractor
from receipts.extractors.costs import (
    BUDGET_USD,
    BudgetExceededError,
    CostLedger,
    UnknownPriceError,
)
from receipts.extractors.vlm import (
    DEFAULT_MODEL,
    REDACTED_DIR,
    MissingKeyError,
    VlmExtractor,
    create_client,
)
from receipts.models import Receipt

RESULTS_DIR = Path("data/results/vlm")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def main(argv: list[str] | None = None) -> int:
    """Return 0 when every requested receipt was extracted, otherwise 1."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m receipts.extract")
    parser.add_argument("ids", nargs="*", help="receipt ids, such as r1")
    parser.add_argument("--all", action="store_true", help="every redacted receipt")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args(argv)
    if args.all == bool(args.ids):
        parser.error("give receipt ids or --all")

    images = _redacted_images()
    ids = list(images) if args.all else list(dict.fromkeys(args.ids))
    if not ids:
        print(f"אין תמונות ב-{REDACTED_DIR.as_posix()}")
        return 1
    try:
        extractor = VlmExtractor(create_client(), args.model)
    except (MissingKeyError, UnknownPriceError) as error:
        print(error)
        return 1

    done = []
    failed = False
    for id in ids:
        try:
            extraction = _extract_one(extractor, id, images.get(id, []))
        except ExtractionError as error:
            print(f"{id}: נכשלה. {error}")
            failed = True
        except BudgetExceededError as error:
            print(error)
            failed = True
            break
        else:
            print(f"{id}: חולצה ({extraction.seconds:.1f} שניות, {extraction.cost_usd:.4f}$)")
            done.append(extraction.receipt)

    _print_checks(done)
    print(f"עלות מצטברת: {CostLedger().spent_usd():.4f}$ מתוך {BUDGET_USD:.2f}$")
    return 1 if failed else 0


def _redacted_images() -> dict[str, list[Path]]:
    """Map each receipt id to its images, in the order r1, r2, r10."""
    images: dict[str, list[Path]] = {}
    if REDACTED_DIR.is_dir():
        for path in sorted(REDACTED_DIR.iterdir(), key=lambda p: (len(p.stem), p.name)):
            if path.suffix.lower() in IMAGE_SUFFIXES:
                images.setdefault(path.stem, []).append(path)
    return images


def _extract_one(extractor: Extractor, id: str, images: list[Path]) -> Extraction:
    if not images:
        raise ExtractionError(f"אין תמונה ב-{REDACTED_DIR.as_posix()}")
    if len(images) > 1:
        raise ExtractionError("יש כמה תמונות עם אותו שם")
    extraction = extractor.extract(images[0])
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{id}.json"
    path.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    return extraction


def _print_checks(receipts: list[Receipt]) -> None:
    # Runs after all extractions, so both receipts of a duplicate pair are flagged.
    if not receipts:
        return
    saved = [
        Extraction.model_validate_json(path.read_text(encoding="utf-8")).receipt
        for path in RESULTS_DIR.glob("*.json")
    ]
    print("\nבדיקה עצמית:")
    for receipt in receipts:
        problems = check(receipt, saved, date.today())
        print(f"{receipt.id}: " + (f"לבדיקה ({', '.join(problems)})" if problems else "תקינה"))


if __name__ == "__main__":
    sys.exit(main())
