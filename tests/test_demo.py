"""The public demo: invented data, no upload, no service and no private files."""
import json
import runpy
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from receipts.checks import check
from receipts.insights import insights
from receipts.models import Receipt
from receipts.storage import SessionStore, Store
from receipts.ui import source

ROOT = Path(__file__).parents[1]
DEMO = ROOT / "demo"
HOW = "איך זה עובד"


def saved_receipts():
    return source.demo_receipts()


def open_demo(entry=ROOT / "app.py"):
    return AppTest.from_file(entry, default_timeout=30).run()


@pytest.fixture
def demo(project, monkeypatch):
    monkeypatch.setenv("DEMO", "1")
    return open_demo()


def texts(app):
    groups = (app.error, app.warning, app.info, app.success, app.caption, app.markdown)
    return "\n".join(e.value for group in groups for e in group)


def button(app, label):
    return next(b for b in app.button if label in b.label)


def show(app, page):
    return app.radio(key="page").set_value(page).run()


# The invented data


def test_ten_receipts_from_three_months_and_two_wait():
    receipts = saved_receipts()
    assert len({r.id for r in receipts}) == 10
    assert {(r.date.year, r.date.month) for r in receipts} == {(2026, 9), (2026, 10), (2026, 11)}
    assert max(r.date for r in receipts) <= source.DEMO_TODAY
    flags = [check(r, receipts, source.DEMO_TODAY) for r in receipts]
    assert sorted(f for f in flags if f) == [["missing_field"], ["total_mismatch"]]


def test_all_four_kinds_of_insights():
    passed = [r for r in saved_receipts() if not check(r, [], source.DEMO_TODAY)]
    kinds = {i.kind for i in insights(passed, source.DEMO_TODAY)}
    assert kinds == {"monthly_change", "price_increase", "store_comparison", "outlier"}


def test_saved_files_match_the_script():
    script = runpy.run_path(str(DEMO / "generate.py"))
    assert script["extracted"]() == saved_receipts()
    for receipt in saved_receipts():
        with Image.open(DEMO / "images" / f"{receipt.id}.jpg") as image:
            assert not image.getexif()
    assert (DEMO / "before.jpg").exists()


# The app


def test_demo_has_no_upload_and_says_it_is_invented(demo):
    assert not demo.exception and not demo.error
    assert demo.radio(key="page").options == [HOW, "קבלות לבדיקה", "תובנות"]
    for page in demo.radio(key="page").options:
        show(demo, page)
        assert not demo.exception and not demo.error
        assert "הדגמה עם נתונים בדויים" in demo.info[0].value
        assert len(demo.file_uploader) == 0
        assert not [b for b in demo.button if "Gemini" in b.label]


def test_how_it_works_shows_the_images_the_data_and_the_check(demo):
    assert len(demo.image) == 2
    assert len(demo.table) == 1
    shown = texts(demo)
    assert "הוכנו מראש" in shown
    assert "48.20" in shown and "51.20" in shown and "3.00" in shown
    button(demo, "לתיקון הקבלה").click().run()
    assert demo.radio(key="page").value == "קבלות לבדיקה"
    assert demo.selectbox(key="receipt").value == source.DEMO_EXAMPLE


def test_dashboard_uses_the_fixed_date(demo):
    show(demo, "תובנות")
    assert "מתחילת נובמבר 2026" in [m.label for m in demo.metric]
    assert "2 קבלות ממתינות" in texts(demo)
    assert len([b for b in demo.button if b.key.startswith("insight-")]) >= 4


def test_visitor_can_correct_a_misread_price(demo):
    show(demo, "קבלות לבדיקה")
    demo.selectbox(key="receipt").set_value(source.DEMO_EXAMPLE).run()
    next(f for f in demo.text_input if f.value == "21.90").set_value("24.90")
    button(demo, "שמירה").click().run()
    assert "לא נמצאו בה בעיות" in texts(demo)


def test_changes_stay_with_the_visitor(demo):
    images = sorted(p.name for p in (DEMO / "images").iterdir())
    show(demo, "קבלות לבדיקה")
    demo.radio(key="receipts_shown").set_value("כל הקבלות").run()
    button(demo, "מחיקת הקבלה").click().run()
    button(demo, "כן, למחוק").click().run()
    assert len(demo.selectbox(key="receipt").options) == 9

    other = show(open_demo(), "קבלות לבדיקה")
    other.radio(key="receipts_shown").set_value("כל הקבלות").run()
    assert len(other.selectbox(key="receipt").options) == 10
    assert sorted(p.name for p in (DEMO / "images").iterdir()) == images
    assert not Path("data/receipts.db").exists()


def test_session_stores_are_separate():
    first, second = SessionStore(), SessionStore()
    first.save(saved_receipts()[0], [])
    assert len(first.approved()) == 1
    assert second.all() == []


def test_without_demo_the_real_app_opens(project, monkeypatch):
    for value in (None, "0"):
        monkeypatch.delenv("DEMO", raising=False)
        if value:
            monkeypatch.setenv("DEMO", value)
        app = open_demo()
        assert len(app.file_uploader) == 1
        assert "בדויים" not in texts(app)
        assert type(source.store()) is Store


# The deployment

GUARD = '''
import json, os, sys
from pathlib import Path
UNNEEDED = {"google.genai", "cv2", "dotenv", "pytesseract", "truststore", "streamlit_drawable_canvas"}
sys.modules.update(dict.fromkeys(UNNEEDED))  # importing any of them now fails
private = []
def watch(event, args):
    if event in ("open", "sqlite3.connect", "os.listdir", "os.scandir"):
        path = os.path.abspath(os.fsdecode(args[0])) if isinstance(args[0], (str, bytes, os.PathLike)) else ""
        folders = (os.getcwd(), os.path.dirname(os.path.dirname(sys.argv[1])))
        if path.startswith(tuple(os.path.join(f, name) for f in folders for name in ("data", ".env"))):
            private.append(path)
sys.addaudithook(watch)
from streamlit.testing.v1 import AppTest
app = AppTest.from_file(sys.argv[1], default_timeout=40).run()
seen = []
for page in app.radio(key="page").options:
    app.radio(key="page").set_value(page).run()
    seen.append([len(app.exception), len(app.error), len(app.file_uploader)])
open("data/probe", "w").close()
print(json.dumps({"seen": seen, "private": [os.path.basename(p) for p in private]}))
'''


def test_deployed_demo_needs_no_extra_packages_and_reads_nothing_private(project):
    """Runs as in the cloud: only the entry file is given, without DEMO."""
    (project / ".env").write_text("GEMINI_API_KEY=x", encoding="utf-8")
    (project / "guard.py").write_text(GUARD, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "guard.py", str(DEMO / "streamlit_app.py")],
        capture_output=True, text=True, encoding="utf-8", timeout=90,
    )
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout.splitlines()[-1])
    assert result["seen"] == [[0, 0, 0]] * 3
    assert result["private"] == ["probe"]  # only the guard's own check that it works


def test_only_the_deployed_demo_is_open_to_the_network():
    def address(folder):
        config = tomllib.loads((folder / ".streamlit/config.toml").read_text(encoding="utf-8"))
        return config["server"]["address"]

    assert address(ROOT) == "localhost"
    assert address(DEMO) == "0.0.0.0"
