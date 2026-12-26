from datetime import date

import pytest
import pytesseract

from receipts.extractors import tesseract
from receipts.extractors.base import ExtractionError
from receipts.extractors.tesseract import (
    TesseractExtractor,
    TesseractSetupError,
    parse_text,
)


def names_and_totals(text):
    return [(i.name, i.total_agorot) for i in parse_text(text, "r1").items]


def test_parse_simple_receipt():
    r = parse_text("מכולת השכונה\n01/12/2026\nחלב 7.10\nלחם 8.90\nסה\"כ 16.00", "r1")
    assert (r.store, r.date, r.total_agorot) == ("מכולת השכונה", date(2026, 12, 1), 1600)
    assert [i.total_agorot for i in r.items] == [710, 890]
    assert [i.name for i in r.items] == ["חלב", "לחם"]
    assert {(i.qty, i.category) for i in r.items} == {(1, "אחר")}
    assert r.id == "r1"


@pytest.mark.parametrize("text", ["", "~~ 12 --\n\n|"])
def test_unreadable_text_leaves_values_empty(text):
    r = parse_text(text, "r1")
    assert (r.store, r.date, r.items, r.total_agorot) == (None, None, [], None)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("01/12/2026", date(2026, 12, 1)),
        ("תאריך: 1.12.26 שעה 10:45", date(2026, 12, 1)),
        ("01-12-2026", date(2026, 12, 1)),
        ("45/13/2026", None),
        ("45/13/2026\n02/12/2026", date(2026, 12, 2)),
    ],
)
def test_date_is_day_first(text, expected):
    assert parse_text(text, "r1").date == expected


def test_date_is_not_read_as_an_item():
    assert names_and_totals("תאריך 01.12.26\nתאריך 01.12.2026") == []


@pytest.mark.parametrize(
    "printed, agorot",
    [
        ("7.10", 710),
        ("7,10", 710),
        ("1,250.00", 125000),
        ("₪7.10", 710),
        ("7.10 ₪", 710),
        ("-7.10", -710),
        ("7.10-", -710),
    ],
)
def test_amount_formats(printed, agorot):
    assert names_and_totals(f"חלב {printed}") == [("חלב", agorot)]


@pytest.mark.parametrize(
    "line",
    ['סה"כ 16.00', "סה״כ 16.00", "סה''כ 16.00", "סהכ 16.00", "סך הכל 16.00", "Total 16.00"],
)
def test_total_spellings(line):
    assert parse_text(line, "r1").total_agorot == 1600


def test_amount_to_pay_is_preferred_over_other_totals():
    text = 'סה"כ 20.00\nסה"כ הנחות 4.00\nסה"כ מע"מ 2.44\nלתשלום 16.00'
    assert parse_text(text, "r1").total_agorot == 1600


def test_total_including_vat_is_a_total():
    assert parse_text('סה"כ כולל מע"מ 16.00', "r1").total_agorot == 1600


def test_unread_total_stays_empty():
    r = parse_text('חלב 7.10\nסה"כ 1b.0\nמזומן 20.00\nעודף 12.90', "r1")
    assert r.total_agorot is None
    assert [i.name for i in r.items] == ["חלב"]


def test_lines_after_the_total_are_not_items():
    assert names_and_totals('חלב 7.10\nסה"כ 7.10\nכרטיס 7.10') == [("חלב", 710)]


def test_column_titles_do_not_end_the_items():
    assert names_and_totals('פריט כמות סה"כ\nחלב 7.10\nסה"כ 7.10') == [("חלב", 710)]


def test_subtotal_is_not_an_item():
    assert names_and_totals("חלב 7.10\nסיכום ביניים 7.10") == [("חלב", 710)]


@pytest.mark.parametrize("amount", ["1.00", "-1.00", "1.00-"])
def test_discounts_are_summed(amount):
    r = parse_text(f'חלב 7.10\nהנחה {amount}\nהנחת מועדון 0.50\nסה"כ 5.60', "r1")
    assert r.discount_agorot == 150
    assert len(r.items) == 1


@pytest.mark.parametrize(
    "line, qty",
    [
        ("חלב 2 x 7.10 14.20", 2),
        ("חלב 7.10 * 2 14.20", 2),
        ("חלב 0.355 X 40.00 14.20", 0.355),
    ],
)
def test_printed_quantity_is_read(line, qty):
    (item,) = parse_text(line, "r1").items
    assert (item.name, item.qty, item.total_agorot) == ("חלב", qty, 1420)


@pytest.mark.parametrize(
    "line",
    ["חלב 14.20", "* חלב 14.20", "חלב * 14.20", "חלב 14.20 *", "* 7290000000000 חלב 14.20"],
)
def test_quantity_is_one_when_the_line_prints_none(line):
    (item,) = parse_text(line, "r1").items
    assert (item.qty, item.total_agorot) == (1, 1420)


@pytest.mark.parametrize(
    "line",
    [
        "חלב 7.10 x 2.00 14.20",  # either side could be the price
        "חלב ? x 7.10 14.20",
        "חלב x 7.10 14.20",
        "חלב 7.10 x ? 14.20",
    ],
)
def test_unclear_printed_quantity_stays_empty(line):
    (item,) = parse_text(line, "r1").items
    assert (item.qty, item.total_agorot) == (None, 1420)


def test_barcode_is_not_part_of_the_name():
    assert names_and_totals("7290000000000 חלב 3% 7.10") == [("חלב 3%", 710)]


def test_direction_marks_are_ignored():
    assert names_and_totals("\u200fחלב \u200e7.10\u200f") == [("חלב", 710)]


def test_extractor_reads_hebrew_and_english_for_free(fake_tesseract, redacted_png):
    extraction = TesseractExtractor().extract(redacted_png)
    assert extraction.receipt == parse_text(fake_tesseract.text, "r1")
    assert extraction.cost_usd == 0
    assert extraction.seconds >= 0
    assert fake_tesseract.langs == ["heb+eng"]


def test_missing_program_is_a_clear_message(fake_tesseract):
    fake_tesseract.languages = pytesseract.TesseractNotFoundError()
    with pytest.raises(TesseractSetupError, match="Tesseract לא מותקן"):
        TesseractExtractor()


@pytest.mark.parametrize("installed, missing", [(["eng", "osd"], "heb"), (["heb"], "eng")])
def test_missing_language_is_a_clear_message(fake_tesseract, installed, missing):
    fake_tesseract.languages = installed
    with pytest.raises(TesseractSetupError, match=missing):
        TesseractExtractor()


@pytest.mark.parametrize(
    "failure",
    [pytesseract.TesseractError(1, "boom"), RuntimeError("Tesseract process timeout")],
)
def test_failed_reading_raises_extraction_error(fake_tesseract, redacted_png, failure):
    extractor = TesseractExtractor()
    fake_tesseract.text = failure
    with pytest.raises(ExtractionError):
        extractor.extract(redacted_png)


def test_damaged_image_raises_extraction_error(fake_tesseract, redacted_png):
    redacted_png.write_bytes(b"not an image")
    with pytest.raises(ExtractionError):
        TesseractExtractor().extract(redacted_png)


def test_windows_install_folder_is_used_when_it_exists(fake_tesseract, tmp_path, monkeypatch):
    program = tmp_path / "tesseract.exe"
    program.touch()
    monkeypatch.setattr(tesseract, "WINDOWS_PROGRAM", program)
    TesseractExtractor()
    assert pytesseract.pytesseract.tesseract_cmd == str(program)
