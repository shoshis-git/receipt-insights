import base64
import io
import json
import re
import tomllib
from datetime import date, timedelta
from pathlib import Path

import pytest
from PIL import Image
from streamlit.runtime.scriptrunner import RerunData, RerunException, StopException
from streamlit.testing.v1 import AppTest

from conftest import ANSWER
from receipts.extractors import costs
from receipts.extractors.vlm import DEFAULT_MODEL
from receipts.models import Item, Receipt
from receipts.storage import Store
from receipts.ui import upload

ROOT = Path(__file__).parents[1]
CONFIRM = "בדקתי שכל הפרטים האישיים מושחרים"
APP_IMAGES = Path("data/redacted/app")


class FakeCanvas:
    """Stands in for the drawing component, which needs a browser."""

    def __init__(self):
        self.drawings = {}

    def __call__(self, image, size, initial, key):
        self.key = key
        self.width = size[0]
        return list(self.drawings.setdefault(key, list(initial)))

    def draw(self, left, top, width, height):
        self.drawings[self.key].append(
            {"left": left, "top": top, "width": width, "height": height}
        )


@pytest.fixture
def canvas(monkeypatch):
    fake = FakeCanvas()
    monkeypatch.setattr(upload, "mark_rectangles", fake)
    return fake


@pytest.fixture
def app(project, canvas, fake_client, monkeypatch):
    prices = f'{{"models": {{"{DEFAULT_MODEL}": {{"input_usd_per_million": 1, "output_usd_per_million": 10}}}}}}'
    costs.PRICES_PATH.write_text(prices, encoding="utf-8")
    monkeypatch.setattr(upload, "create_client", lambda: fake_client)
    fake_client.reply = answer()
    return AppTest.from_file(ROOT / "app.py", default_timeout=30).run()


def answer(**changes):
    return json.dumps({**ANSWER, "date": date.today().isoformat(), **changes})


def photo(size=(900, 600), color="white"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return buffer.getvalue()


def add_photo(app, name="receipt.png", content=None):
    app.file_uploader[0].upload(name, content or photo(), "image/png").run()
    return app


def test_both_images_say_that_a_long_receipt_is_scrolled(app):
    add_photo(app)
    assert texts(app).count("יש לגלול בתוך התמונה") == 2


def button(app, label):
    return next(b for b in app.button if label in b.label)


def confirm(app):
    app.checkbox(key="confirmed").check().run()
    return app


def shown_jpeg(app):
    (html,) = [h.value for h in app.html if "base64," in h.value]
    return base64.b64decode(re.search(r"base64,([^\"]+)", html)[1])


def sent_jpeg(fake_client, n=-1):
    return fake_client.requests[n].contents[0].inline_data.data


def texts(app):
    groups = (app.error, app.warning, app.info, app.success, app.caption, app.markdown)
    return "\n".join(e.value for group in groups for e in group)


# Settings


def test_app_is_local_and_sends_no_statistics():
    config = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert config["server"]["address"] == "localhost"
    assert config["browser"]["gatherUsageStats"] is False
    assert config["client"]["showErrorDetails"] == "none"


def test_big_upload_is_not_written_to_a_temporary_file(app):
    import asyncio

    from starlette.requests import Request

    limit = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))
    content = b"x" * (limit["server"]["maxUploadSize"] * 1024 * 1024)
    head = b'--b\r\nContent-Disposition: form-data; name="f"; filename="r.jpg"\r\n\r\n'
    body = head + content + b"\r\n--b--\r\n"

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    headers = [(b"content-type", b"multipart/form-data; boundary=b")]
    request = Request({"type": "http", "method": "PUT", "headers": headers}, receive)

    async def read_form():
        return await request.form()

    form = asyncio.run(read_form())
    assert form["f"].size == len(content)
    assert not form["f"].file._rolled


# Upload and redaction


def test_opens_without_errors(app):
    assert not app.exception
    assert not app.error


def test_shows_exactly_the_image_that_is_sent(app, canvas, fake_client):
    add_photo(app)
    canvas.draw(100, 100, 200, 50)
    app.run()
    shown = shown_jpeg(app)
    scale = 900 / canvas.width
    img = Image.open(io.BytesIO(shown))
    assert max(img.getpixel((round(200 * scale), round(125 * scale)))) < 10
    assert min(img.getpixel((round(200 * scale), round(300 * scale)))) > 245
    confirm(app)
    button(app, "שליחה").click().run()
    assert not app.exception
    assert sent_jpeg(fake_client) == shown


def test_only_the_redacted_image_is_saved(app, canvas, project):
    before = {p for p in project.rglob("*") if p.is_file()}
    add_photo(app)
    canvas.draw(100, 100, 200, 50)
    app.run()
    assert {p for p in project.rglob("*") if p.is_file()} == before
    confirm(app)
    button(app, "שליחה").click().run()
    (path,) = APP_IMAGES.iterdir()
    added = {p for p in project.rglob("*") if p.is_file()} - before
    assert added == {project / path, project / "data/receipts.db", project / "data/results/costs.jsonl"}
    scale = 900 / canvas.width
    with Image.open(path) as img:
        assert img.getpixel((round(200 * scale), round(125 * scale))) == (0, 0, 0)


def test_sending_needs_the_confirmation(app, fake_client):
    add_photo(app)
    assert app.checkbox(key="confirmed").label == CONFIRM
    assert button(app, "שליחה").disabled
    confirm(app)
    assert not button(app, "שליחה").disabled
    assert fake_client.calls == 0


def test_every_change_resets_the_confirmation(app, canvas):
    add_photo(app)
    confirm(app)
    canvas.draw(10, 10, 50, 50)
    app.run()
    assert not app.checkbox(key="confirmed").value
    assert button(app, "שליחה").disabled
    confirm(app)
    button(app, "ביטול הסימון האחרון").click().run()
    assert not app.checkbox(key="confirmed").value
    confirm(app)
    add_photo(app, "other.png", photo(color="gray"))
    assert not app.checkbox(key="confirmed").value


def test_click_that_arrives_with_a_new_drawing_does_not_send(app, canvas, fake_client):
    add_photo(app)
    confirm(app)
    canvas.draw(10, 10, 50, 50)
    button(app, "שליחה").click().run()
    assert fake_client.calls == 0


def test_marks_can_be_cancelled(app, canvas):
    add_photo(app)
    clean = shown_jpeg(app)
    canvas.draw(10, 10, 50, 50)
    canvas.draw(200, 200, 50, 50)
    app.run()
    both = shown_jpeg(app)
    button(app, "ביטול הסימון האחרון").click().run()
    assert shown_jpeg(app) not in (clean, both)
    button(app, "ניקוי כל הסימונים").click().run()
    assert shown_jpeg(app) == clean


def test_one_click_sends_once_even_after_reruns(app, fake_client):
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    app.run()
    app.run()
    assert fake_client.calls == 1
    assert not [b for b in app.button if "שליחה" in b.label]
    assert len(list(APP_IMAGES.iterdir())) == 1


def test_opening_the_app_again_does_not_send(app, fake_client):
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert fake_client.calls == 1


def test_says_where_the_image_goes_and_the_cost_so_far(app):
    costs.CostLedger().add("r1", "m", 1, 1, 1.25)
    add_photo(app)
    assert "Gemini" in texts(app)
    assert "1.2500$" in texts(app)


def test_result_is_saved_with_its_check(app, fake_client):
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    (receipt,) = Store().approved()
    assert receipt.total_agorot == 1420
    assert (APP_IMAGES / f"{receipt.id}.png").exists()

    button(app, "קבלה נוספת").click().run()
    fake_client.reply = answer(total_agorot=9999)
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    ((second, flags),) = Store().pending()
    assert flags == ["total_mismatch"]
    assert second.id != receipt.id
    assert "ממתינה לבדיקה" in texts(app)


def test_clean_result_is_shown_with_a_link_to_edit_it(app):
    Store().save(make("app-0", store="ירקן"), [])
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    shown = texts(app)
    for part in [ANSWER["store"], f"{date.today():%d/%m/%Y}", "14.20", "כדאי לוודא שהשמות נכונים"]:
        assert part in shown
    button(app, "עריכת הקבלה").click().run()
    assert app.radio(key="page").value == "קבלות לבדיקה"
    assert field(app, "חנות").value == ANSWER["store"]


class FakeStatus:
    """Records the stages. Streamlit may stop the run at any update."""

    def __init__(self, error=None):
        self.stages = []
        self.error = error

    def __call__(self, label):
        self.stages.append(label)
        return self

    def update(self, label):
        if self.error:
            raise self.error
        self.stages.append(label)


def test_stages_are_shown_in_order(app, fake_client, monkeypatch):
    status = FakeStatus()
    monkeypatch.setattr(upload.st, "status", status)
    seen = []
    generate = fake_client.models.generate_content
    fake_client.models.generate_content = lambda **k: seen.append(len(status.stages)) or generate(**k)
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    assert [stage.split()[0] for stage in status.stages] == ["שומר", "שולח", "בודק"]
    assert seen == [2]


def test_interruption_during_sending_does_not_lose_the_receipt(app, fake_client, monkeypatch):
    monkeypatch.setattr(upload.st, "status", FakeStatus(StopException()))
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    assert fake_client.calls == 1
    assert len(Store().approved()) == 1
    assert len(list(APP_IMAGES.iterdir())) == 1


def test_stage_is_shown_despite_a_second_click_that_is_handled_later():
    second_click = RerunException(RerunData())

    class Status(FakeStatus):
        def update(self, label):
            error, self.error = self.error, None
            if error:
                raise error
            super().update(label)

    status = Status(second_click)
    stages = upload.Stages(status)
    stages.show("שולח")
    assert status.stages == ["שולח"]
    with pytest.raises(RerunException):
        stages.finish()


def test_failure_is_a_clear_message_and_can_be_retried(app, fake_client):
    add_photo(app)
    confirm(app)
    fake_client.replies = ["bad", "bad"]
    button(app, "שליחה").click().run()
    assert "אינה קבלה תקינה" in app.error[0].value
    assert not app.exception
    assert list(APP_IMAGES.iterdir()) == []
    assert Store().pending() == Store().approved() == []
    calls = fake_client.calls
    app.run()
    assert fake_client.calls == calls
    button(app, "שליחה").click().run()
    assert len(Store().approved()) == 1
    assert not app.error


def test_budget_blocks_sending(app, fake_client):
    costs.CostLedger().add("r1", "m", 1, 1, costs.BUDGET_USD)
    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    assert "תקרה" in app.error[0].value
    assert fake_client.calls == 0


def test_file_that_is_not_an_image_is_a_clear_message(app):
    add_photo(app, content=b"not an image")
    assert "לא ניתן לפתוח" in app.error[0].value
    assert not app.exception


@pytest.mark.parametrize("name", ["t1.jpg", "T20.png"])
def test_test_receipts_are_refused(app, name):
    add_photo(app, name)
    assert "קבלות הבדיקה" in app.error[0].value
    assert not app.checkbox


def test_unexpected_error_is_shown_without_details(app, monkeypatch):
    def fail(_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(upload, "prepare", fail)
    add_photo(app)
    assert not app.exception
    assert len(app.error) == 1
    assert "secret" not in texts(app)


def test_app_images_do_not_affect_the_extract_command(app, fake_client, capsys):
    from receipts import extract

    add_photo(app)
    confirm(app)
    button(app, "שליחה").click().run()
    assert extract.main(["--all", "--method", "tesseract"]) == 1
    assert "אין תמונות" in capsys.readouterr().out


# Receipts to check


def make(id="app-1", store="מכולת", day=None, total=1420, items=None, **changes):
    if items is None:
        items = [Item(name="חלב", qty=2, total_agorot=1420, category="מזון")]
    day = day or date.today()
    return Receipt(id=id, store=store, date=day, items=items, total_agorot=total, **changes)


def open_page(app, name, image_ids=()):
    for id in image_ids:
        APP_IMAGES.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 90)).save(APP_IMAGES / f"{id}.png")
    return app.radio(key="page").set_value(name).run()


def review(app, *receipts):
    for receipt, flags in receipts:
        Store().save(receipt, flags)
    return open_page(app, "קבלות לבדיקה", [r.id for r, _ in receipts])


def field(app, label, n=0):
    return [f for f in app.text_input if f.label == label][n]


def test_review_without_receipts(app):
    review(app)
    assert not app.exception
    assert "עדיין אין קבלות" in texts(app)


def test_review_when_nothing_is_waiting(app):
    review(app, (make(), []))
    assert "אין קבלות שממתינות" in texts(app)


def test_flags_are_explained_in_hebrew(app):
    flags = ["total_mismatch", "missing_field", "bad_date", "duplicate"]
    review(app, (make(total=9999), flags))
    shown = texts(app)
    assert not any(flag in shown for flag in flags)
    for part in ["לא מתאים לסכום הכולל", "חסר", "תאריך", "כבר קיימת"]:
        assert part in shown


def test_review_shows_the_redacted_image_and_prices_in_shekels(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    assert len(app.image) == 1
    assert field(app, "סכום כולל (₪)").value == "99.99"
    assert field(app, "מחיר (₪)").value == "14.20"
    assert field(app, "כמות").value == "2"


def test_missing_image_does_not_block_the_form(app):
    Store().save(make(total=9999), ["total_mismatch"])
    open_page(app, "קבלות לבדיקה")
    assert not app.exception
    assert field(app, "סכום כולל (₪)").value == "99.99"


def test_correction_is_checked_again_and_enters_the_insights(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    field(app, "סכום כולל (₪)").set_value("14.20")
    button(app, "שמירה").click().run()
    assert Store().approved() == [make()]
    assert "נכנסה לתובנות" in texts(app)


def test_remaining_flags_can_be_approved_anyway(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    field(app, "סכום כולל (₪)").set_value("50")
    button(app, "שמירה").click().run()
    assert Store().pending() == [(make(total=5000), ["total_mismatch"])]
    assert "לא מתאים לסכום הכולל" in texts(app)
    button(app, "אישור בכל זאת").click().run()
    assert Store().approved() == [make(total=5000)]


def test_approval_with_unsaved_changes_checks_them_first(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    field(app, "חנות").set_value("")
    button(app, "אישור בכל זאת").click().run()
    assert Store().approved() == []
    ((saved, flags),) = Store().pending()
    assert (saved.store, flags) == (None, ["total_mismatch", "missing_field"])
    button(app, "אישור בכל זאת").click().run()
    assert Store().approved() == [saved]


@pytest.mark.parametrize("label, text", [("מחיר (₪)", "7,10"), ("כמות", "שתיים"), ("סכום כולל (₪)", "x")])
def test_unreadable_number_is_a_clear_message_and_nothing_is_saved(app, label, text):
    pending = (make(total=9999), ["total_mismatch"])
    review(app, pending)
    field(app, label).set_value(text)
    button(app, "שמירה").click().run()
    assert app.error
    assert not app.exception
    assert field(app, label).value == text
    assert Store().pending() == [pending]


def test_items_can_be_added_and_removed(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    button(app, "הוספת פריט").click().run()
    field(app, "שם הפריט", 1).set_value("לחם")
    field(app, "כמות", 1).set_value("1")
    field(app, "מחיר (₪)", 1).set_value("99.99")
    next(c for c in app.checkbox if c.label == "מחיקה").check()
    button(app, "שמירה").click().run()
    (saved,) = Store().approved()
    assert [(i.name, i.qty, i.total_agorot, i.category) for i in saved.items] == [("לחם", 1, 9999, "אחר")]


def test_empty_added_row_is_ignored_and_nameless_item_is_an_error(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    button(app, "הוספת פריט").click().run()
    button(app, "שמירה").click().run()
    assert len(Store().pending()[0][0].items) == 1
    button(app, "הוספת פריט").click().run()
    field(app, "מחיר (₪)", 1).set_value("5")
    button(app, "שמירה").click().run()
    assert "שם" in app.error[0].value


def test_receipt_is_not_its_own_duplicate_but_others_are_found(app):
    review(app, (make("app-1"), []), (make("app-2", total=9999), ["total_mismatch"]))
    field(app, "סכום כולל (₪)").set_value("14.20")
    button(app, "שמירה").click().run()
    assert Store().pending()[0][1] == ["duplicate"]


def test_unusual_saved_values_can_be_opened(app):
    odd = make(day=date(1926, 1, 1), store=None, total=None, items=[], discount_agorot=-100)
    review(app, (odd, ["missing_field", "bad_date"]))
    assert not app.exception and not app.error
    button(app, "אישור בכל זאת").click().run()
    assert Store().approved() == [odd]


def test_receipt_to_check_can_be_chosen(app):
    review(app, (make("app-1", total=9999), ["total_mismatch"]), (make("app-2", store="ירקן", total=8888), ["total_mismatch"]))
    app.selectbox(key="receipt").set_value("app-2").run()
    assert field(app, "חנות").value == "ירקן"


# Editing and deleting saved receipts


def show_all(app):
    return app.radio(key="receipts_shown").set_value("כל הקבלות").run()


def test_only_waiting_receipts_are_shown_first(app):
    review(app, (make("app-1"), []), (make("app-2", total=9999), ["total_mismatch"]))
    assert len(app.selectbox(key="receipt").options) == 1
    show_all(app)
    assert len(app.selectbox(key="receipt").options) == 2


def test_approved_receipt_stays_approved_after_a_clean_edit(app):
    show_all(review(app, (make(), [])))
    assert not [b for b in app.button if "אישור" in b.label]
    field(app, "שם הפריט").set_value("חלב 3%")
    button(app, "שמירה").click().run()
    (saved,) = Store().approved()
    assert saved.items[0].name == "חלב 3%"
    assert field(app, "שם הפריט").value == "חלב 3%"


def test_approved_receipt_with_a_new_problem_waits_again(app):
    show_all(review(app, (make(), [])))
    field(app, "סכום כולל (₪)").set_value("99.99")
    button(app, "שמירה").click().run()
    assert Store().approved() == []
    assert Store().pending() == [(make(total=9999), ["total_mismatch"])]
    assert "לא מתאים לסכום הכולל" in texts(app)
    button(app, "אישור בכל זאת").click().run()
    assert Store().approved() == [make(total=9999)]


def test_same_looking_receipts_have_different_labels(app):
    show_all(review(app, (make("app-1"), []), (make("app-2"), []), (make("app-3"), [])))
    assert len(set(app.selectbox(key="receipt").options)) == 3


def test_browser_is_told_which_receipt_is_open(app):
    """Otherwise the list keeps showing the name of a deleted or renamed receipt."""
    show_all(review(app, (make("app-1"), []), (make("app-2", store="ירקן"), [])))
    button(app, "מחיקת הקבלה").click().run()
    button(app, "כן, למחוק").click().run()
    opened = field(app, "חנות").value
    assert app.selectbox(key="receipt").proto.set_value
    assert opened in app.selectbox(key="receipt").proto.raw_value
    field(app, "חנות").set_value("שם חדש")
    button(app, "שמירה").click().run()
    assert app.selectbox(key="receipt").proto.set_value
    assert "שם חדש" in app.selectbox(key="receipt").proto.raw_value


def test_deleting_asks_first_and_can_be_cancelled(app):
    review(app, (make(total=9999), ["total_mismatch"]))
    button(app, "מחיקת הקבלה").click().run()
    assert len(Store().all()) == 1
    assert "לא ניתן לשחזר" in texts(app)
    button(app, "ביטול").click().run()
    assert len(Store().all()) == 1
    assert not [b for b in app.button if "כן, למחוק" in b.label]


def test_confirmation_is_only_for_the_receipt_it_was_asked_for(app):
    review(app, (make("app-1", total=9999), ["total_mismatch"]), (make("app-2", total=8888), ["total_mismatch"]))
    button(app, "מחיקת הקבלה").click().run()
    app.selectbox(key="receipt").set_value("app-2").run()
    assert not [b for b in app.button if "כן, למחוק" in b.label]
    app.selectbox(key="receipt").set_value("app-1").run()
    assert not [b for b in app.button if "כן, למחוק" in b.label]


def test_deleting_removes_only_the_record_and_its_image(app):
    others = [Path("data/redacted/app-1.png"), Path("data/raw/app-1.png"), Path("data/labels/app-1.json")]
    for path in others:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    show_all(review(app, (make("app-1"), []), (make("app-2"), [])))
    app.selectbox(key="receipt").set_value("app-1").run()
    button(app, "מחיקת הקבלה").click().run()
    button(app, "כן, למחוק").click().run()
    assert [r.id for r in Store().all()] == ["app-2"]
    assert [p.name for p in APP_IMAGES.iterdir()] == ["app-2.png"]
    assert all(path.exists() for path in others)
    assert "נמחקו" in texts(app)


def test_receipt_without_an_image_can_be_deleted(app):
    Store().save(make(total=9999), ["total_mismatch"])
    open_page(app, "קבלות לבדיקה")
    button(app, "מחיקת הקבלה").click().run()
    button(app, "כן, למחוק").click().run()
    assert Store().all() == []
    assert not app.error


def test_record_is_kept_when_its_image_cannot_be_deleted(app, monkeypatch):
    review(app, (make(total=9999), ["total_mismatch"]))
    button(app, "מחיקת הקבלה").click().run()

    def fail(*_, **__):
        raise PermissionError("secret path")

    monkeypatch.setattr(Path, "unlink", fail)
    button(app, "כן, למחוק").click().run()
    assert len(Store().all()) == 1
    assert "לא נמחקה" in app.error[0].value and "secret" not in texts(app)


# Insights

MONTH = date.today().replace(day=1)
LAST = (MONTH - timedelta(days=1)).replace(day=5)
BEFORE = (LAST.replace(day=1) - timedelta(days=1)).replace(day=5)


def item(total, category="מזון", name="חלב"):
    return Item(name=name, qty=1, total_agorot=total, category=category)


def dashboard(app, *receipts, waiting=()):
    for receipt in receipts:
        Store().save(receipt, [])
    for receipt in waiting:
        Store().save(receipt, ["total_mismatch"])
    return open_page(app, "תובנות", [r.id for r in (*receipts, *waiting)])


def two_months():
    return (
        make("app-1", day=BEFORE, total=10000, items=[item(10000)]),
        make("app-2", day=LAST, total=13000, items=[item(12000), item(1000, "ניקיון", "סבון")]),
    )


def metrics(app):
    return {m.label: m.value for m in app.metric}


def test_dashboard_without_receipts(app):
    dashboard(app)
    assert not app.exception
    assert "עדיין אין קבלות" in texts(app)


def test_summary_and_waiting_receipts_that_are_not_included(app):
    dashboard(app, *two_months(), waiting=[make("app-3", total=99900)])
    assert metrics(app)["סך ההוצאות"] == "230.00 ₪"
    assert metrics(app)["קבלות"] == "2"
    assert "קבלה אחת ממתינה" in app.warning[0].value and "לא נכללת" in app.warning[0].value


def test_only_waiting_receipts(app):
    dashboard(app, waiting=[make("app-3"), make("app-4")])
    assert not app.metric
    assert "2 קבלות ממתינות" in texts(app) and "לא נכללות" in texts(app)


def test_receipt_without_a_total_is_mentioned_and_not_counted_as_zero(app):
    dashboard(app, *two_months(), make("app-3", total=None))
    assert metrics(app)["סך ההוצאות"] == "230.00 ₪"
    assert "קבלות בלי סכום כולל, שלא נכללות בסך ההוצאות: 1" in texts(app)


def test_clicking_an_insight_shows_its_receipts(app):
    dashboard(app, *two_months())
    assert not app.image
    button(app, "ההוצאה על מזון עלתה").click().run()
    assert not app.exception
    assert len(app.image) == 2
    assert f"{LAST:%d/%m/%Y}" in texts(app) and f"{BEFORE:%d/%m/%Y}" in texts(app)
    button(app, "ההוצאה על מזון עלתה").click().run()
    assert not app.image


def test_no_insights_is_said_clearly(app):
    dashboard(app, make())
    assert "עדיין אין תובנות" in texts(app)


def test_names_with_symbols_are_shown_as_they_are(app):
    receipts = [make(f"app-{n}", store="*סופר*", day=LAST, total=t, items=[item(t, name="$חלב$")])
                for n, t in enumerate([100, 100, 900])]
    dashboard(app, *receipts)
    button(app, "קנייה של").click().run()
    assert not app.exception
    assert r"\*סופר\*" in texts(app)


def test_monthly_totals_by_category():
    from receipts.ui.dashboard import monthly_totals

    refund = make("r", day=LAST, items=[item(-2000), item(None)])
    undated = make("u").model_copy(update={"date": None})
    months, totals = monthly_totals([*two_months(), refund, undated])
    assert months == [BEFORE.replace(day=1), LAST.replace(day=1)]
    assert totals == {
        (months[0], "מזון"): 10000, (months[1], "מזון"): 10000, (months[1], "ניקיון"): 1000}


def test_chart_covers_empty_months_and_at_most_a_year():
    from receipts.ui.dashboard import monthly_totals

    receipts = [make("a", day=date(2026, 9, 1)), make("b", day=date(2026, 11, 30))]
    assert monthly_totals(receipts)[0] == [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)]
    receipts.append(make("old", day=date(2006, 1, 1)))
    months, totals = monthly_totals(receipts)
    assert (len(months), months[0], months[-1]) == (12, date(2025, 12, 1), date(2026, 11, 1))
    assert sum(totals.values()) == 2840
