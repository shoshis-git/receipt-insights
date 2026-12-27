from datetime import date
from pathlib import Path

import pytest

from conftest import write_split
from receipts.evaluate import main, score
from receipts.extractors.base import Extraction
from receipts.models import Item, Receipt


def item(name="חלב", total=710, qty=1, category="מזון"):
    return Item(name=name, qty=qty, total_agorot=total, category=category)


def make(id="r1", store="מכולת הדוגמה", items=None, **changes):
    items = [item()] if items is None else items
    total = sum(i.total_agorot or 0 for i in items)
    fields = {"date": date.today(), "total_agorot": total, **changes}
    return Receipt(id=id, store=store, items=items, **fields)


@pytest.fixture
def label():
    return make()


@pytest.fixture
def labels():
    return {"r1": make("r1"), "r2": make("r2")}


@pytest.fixture
def two_correct(labels):
    return dict(labels)


@pytest.fixture
def two_wrong():
    return {"r1": make("r1", total_agorot=1), "r2": make("r2", store="ירקן")}


def score_one(pred, label, flags=()):
    return score({"r1": pred}, {"r1": label}, {"r1": list(flags)})


def test_failed_extraction_counts_as_wrong(label):
    assert score({"r1": None}, {"r1": label}, {}).total_acc == 0


def test_caught_errors_is_share_of_wrong_receipts_flagged(two_wrong, labels):
    s = score(two_wrong, labels, {"r1": ["total_mismatch"], "r2": []})
    assert s.caught_errors == 0.5


def test_false_alarms_is_share_of_correct_receipts_flagged(two_correct, labels):
    s = score(two_correct, labels, {"r1": ["missing_field"], "r2": []})
    assert s.false_alarms == 0.5


@pytest.mark.parametrize("preds", [{"r1": None}, {}])
def test_failed_or_missing_extraction_is_wrong_in_every_measure(preds, label):
    s = score(preds, {"r1": label}, {})
    assert (s.total_acc, s.date_acc, s.store_acc, s.item_recall) == (0, 0, 0, 0)
    assert s.caught_errors == 0
    assert (s.item_precision, s.category_acc, s.false_alarms) == (None, None, None)


def test_perfect_reading(label):
    s = score_one(label, label)
    assert (s.total_acc, s.date_acc, s.store_acc) == (1, 1, 1)
    assert (s.item_precision, s.item_recall, s.category_acc) == (1, 1, 1)
    assert (s.caught_errors, s.false_alarms) == (None, 0)


def test_measures_without_data_are_none():
    s = score({}, {}, {})
    assert s.total_acc is None
    assert s.item_recall is None


def test_value_that_is_unreadable_in_the_label_should_stay_empty():
    label = make(store=None, date=None, total_agorot=None)
    assert score_one(label, label).false_alarms == 0
    guessed = score_one(make(), label)
    assert (guessed.store_acc, guessed.date_acc, guessed.total_acc) == (0, 0, 0)


@pytest.mark.parametrize(
    "printed, read, correct",
    [
        ("מכולת הדוגמה", 'מכולת-ה"דוגמה', True),
        ("מכולת הדוגמה", "מכולת  הדוגמא", True),
        ("אבגדה", "אבגדו", True),  # exactly 80%
        ("אבגד", "אבגו", False),  # 75%
        ("מכולת", "מכולת הדוגמה סניף צפון", True),
        ("מכולת הדוגמה סניף צפון", "הדוגמה", True),
        ("מכולת", "מכולתא בעיר הגדולה", False),  # not a whole word
        ("מכולת", "ירקן", False),
        ("מכולת", "?!", False),
        ("מכולת", None, False),
    ],
)
def test_store_names(printed, read, correct):
    assert score_one(make(store=read), make(store=printed)).store_acc == correct


@pytest.mark.parametrize(
    "read, correct",
    [
        (item(), True),
        (item(name="ח.ל.ב"), True),
        (item(category="אחר"), True),
        (item(name="לחם"), False),
        (item(name="חלב טרי מהמשק"), False),  # containment is for stores only
        (item(total=711), False),
        (item(qty=2), False),
        (item(qty=None), False),
    ],
)
def test_item_needs_price_quantity_and_name(read, correct):
    s = score_one(make(items=[read], total_agorot=710), make(items=[item()]))
    assert (s.item_precision, s.item_recall) == (correct, correct)
    assert (s.caught_errors is None) == correct


def test_category_is_measured_only_on_correct_items_and_separately():
    label = make(items=[item(), item("לחם", 890), item("סבון", 500, category="ניקיון")])
    pred = make(items=[item(), item("לחם", 890, category="אחר"), item("סבון", 501)])
    assert score_one(pred, label).category_acc == 0.5


def test_wrong_category_alone_does_not_make_a_receipt_wrong(label):
    s = score_one(make(items=[item(category="אחר")]), label, ["missing_field"])
    assert (s.caught_errors, s.false_alarms) == (None, 1)


def test_missed_and_invented_items():
    label = make(items=[item(), item("לחם", 890)])
    missed = score_one(make(items=[item()], total_agorot=1600), label, ["total_mismatch"])
    assert (missed.item_precision, missed.item_recall) == (1, 0.5)
    assert missed.caught_errors == 1
    invented = score_one(label, make(items=[item()], total_agorot=1600))
    assert (invented.item_precision, invented.item_recall) == (0.5, 1)
    assert invented.caught_errors == 0


def test_repeated_item_is_matched_once():
    s = score_one(make(items=[item(), item()], total_agorot=710), make())
    assert (s.item_precision, s.item_recall) == (0.5, 1)


def test_each_item_is_matched_to_the_closest_name():
    label = make(items=[item("יוגורט תות 1", category="מזון"), item("יוגורט תות 2", category="אחר")])
    pred = make(items=[item("יוגורט תות 2", category="אחר"), item("יוגורט תות 1", category="מזון")])
    assert score_one(pred, label).category_acc == 1


# The command


@pytest.fixture
def save(project):
    def write(path, model):
        path = Path("data") / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(model.model_dump_json(), encoding="utf-8")

    return write


@pytest.fixture
def small_project(save):
    """r1 is read well by vlm only, r2 is synthetic and was never extracted."""
    write_split(dev=["r1", "r2"], test=["t1"], synthetic=["r2"])
    for id in ["r1", "r2", "t1"]:
        save(f"labels/{id}.json", make(id, store="חנות סודית", items=[item("פריט סודי", 98765)]))
    good = make("r1", store="חנות סודית", items=[item("פריט סודי", 98765)])
    bad = make("r1", store="אחרת", items=[])
    save("results/vlm/r1.json", Extraction(receipt=good, seconds=2.5, cost_usd=0.002))
    save("results/tesseract/r1.json", Extraction(receipt=bad, seconds=4, cost_usd=0))


def rows(out):
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in out.splitlines() if line.startswith("|")]
    return {row[0]: row[1:] for row in cells}


def test_prints_both_methods_side_by_side(small_project, capsys):
    assert main(["--split", "dev"]) == 0
    out = capsys.readouterr().out
    assert "2 קבלות" in out
    assert "1 נוצרו במחשב" in out
    table = rows(out)
    assert table["סכום כולל"] == ["1/2 (50.0%)", "0/2 (0.0%)"]
    assert table["פריטים שהוחזרו ונכונים"] == ["1/1 (100.0%)", "לא רלוונטי"]
    assert table["פריטים בקבלה שנקראו נכון"] == ["1/2 (50.0%)", "0/2 (0.0%)"]
    assert table["חילוצים שחסרים או נכשלו"] == ["1/2 (50.0%)", "1/2 (50.0%)"]
    assert table["טעויות שנתפסו"] == ["0/1 (0.0%)", "1/2 (50.0%)"]
    assert table["אזעקות שווא"] == ["0/1 (0.0%)", "לא רלוונטי"]
    assert table["עלות ממוצעת לחילוץ"] == ["0.0020$", "0.0000$"]
    assert table["זמן ממוצע לחילוץ"] == ["2.5 שניות", "4.0 שניות"]


def test_group_without_results(small_project, capsys):
    assert main(["--split", "test"]) == 0
    out = capsys.readouterr().out
    assert "0 נוצרו במחשב" in out
    table = rows(out)
    assert table["סכום כולל"] == ["0/1 (0.0%)", "0/1 (0.0%)"]
    assert table["עלות ממוצעת לחילוץ"] == ["לא רלוונטי", "לא רלוונטי"]


def test_output_has_no_details_from_the_receipts(small_project, capsys):
    main(["--split", "dev"])
    out = capsys.readouterr().out
    for detail in ["סודי", "98765", "987.65", "אחרת"]:
        assert detail not in out


def test_split_must_be_chosen(small_project):
    with pytest.raises(SystemExit):
        main([])


@pytest.mark.parametrize("path", ["labels/r99.json", "results/vlm/r99.json"])
def test_receipt_missing_from_the_split_is_a_clear_error(small_project, save, capsys, path):
    save(path, make("r99"))
    assert main(["--split", "dev"]) == 1
    out = capsys.readouterr().out
    assert "r99" in out and "split.json" in out


def test_missing_label_is_a_clear_error(small_project, capsys):
    Path("data/labels/r2.json").unlink()
    assert main(["--split", "dev"]) == 1
    assert "r2" in capsys.readouterr().out


@pytest.mark.parametrize("path", ["labels/r1.json", "results/vlm/r1.json"])
def test_damaged_file_is_named_without_its_content(small_project, capsys, path):
    (Path("data") / path).write_text('{"store": "סודי"}', encoding="utf-8")
    assert main(["--split", "dev"]) == 1
    out = capsys.readouterr().out
    assert path in out
    assert "סודי" not in out


def test_duplicates_are_flagged_within_the_group(save, project, capsys):
    write_split(dev=["r1", "r2"], test=[], synthetic=[])
    for id in ["r1", "r2"]:
        save(f"labels/{id}.json", make(id))
        save(f"results/vlm/{id}.json", Extraction(receipt=make(id), seconds=1, cost_usd=0))
    main(["--split", "dev"])
    assert rows(capsys.readouterr().out)["אזעקות שווא"][0] == "2/2 (100.0%)"
