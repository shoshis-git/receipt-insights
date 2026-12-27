# תוכנית עבודה

> למי שמבצע: עובדים משימה אחר משימה לפי superpowers:executing-plans או superpowers:subagent-driven-development.

**מטרה:** מערכת שקוראת קבלות בעברית, בודקת את עצמה ומציגה תובנות על הוצאות, עם דיוק מדוד.

**מבנה:** התמונה מוכנה ומושחרת במחשב, מודל ראייה-שפה חיצוני מחלץ JSON, וקוד מקומי בודק, שומר ומחשב. שתי שיטות החילוץ מממשות אותו ממשק, ולכן אפשר להחליף ולהשוות ביניהן.

**טכנולוגיה:** Python, Pillow, OpenCV, Gemini API (`google-genai`), pytesseract, pydantic, SQLite, Streamlit, pytest.

**אפיון:** `docs/spec.md`

## כללים לכל המשימות

- כל הסכומים נשמרים באגורות, כמספרים שלמים.
- סטייה מותרת בין הפריטים לסכום הכולל: עד 10 אגורות.
- קטגוריות: מזון, ניקיון, בית, ביגוד, תחבורה, שירותים (מנויים ושירותים שאינם מוצר), אחר.
- לשירות החיצוני נשלחים רק קבצים מתוך `data/redacted/`.
- `data/` ומפתח השירות (`.env`) לא נכנסים ל-GitHub.
- פיתוח: 11 קבלות: 4 מצולמות, 3 PDF ו-4 שנוצרו במחשב.
- בדיקה סופית: 20 קבלות נייר אמיתיות שצולמו (t1 עד t20). קבלות שנוצרו במחשב לא נכללות בה, ולא מכוונים את המערכת לפיה.
- הקוד רץ ב-Windows, בלי כרטיס גרפי.

## ענפים ו-commits

ה-commit הראשון נכנס ישר ל-`main`: `chore: initial commit`, עם `.gitignore`, `CLAUDE.md` ו-`docs/`. אחריו, ענף ו-Pull Request לכל משימה.

| משימה | ענף | commits |
| --- | --- | --- |
| 1 | `feat/data-models` | `chore: add project skeleton` · `feat: add receipt models and label loading` |
| 2 | `feat/image-redaction` | `feat: straighten and crop receipt photos` · `feat: redact personal details` |
| 3 | `feat/self-checks` | `feat: check totals and missing fields` · `feat: flag bad dates and duplicates` |
| 4 | `feat/vlm-extractor` | `feat: add extractor interface` · `feat: extract receipts with vision model` · `feat: retry and report failed extractions` |
| 5 | `feat/tesseract-baseline` | `feat: parse receipt text` · `feat: add tesseract extractor` |
| 6 | `feat/evaluation` | `feat: score extraction accuracy` |
| 6, הדוח | `docs/accuracy-report` | `docs: add accuracy report` |
| 7 | `feat/insights` | `feat: store receipts in sqlite` · `feat: compute spending insights` · `feat: phrase insights with number guard` |
| 8 | `feat/streamlit-app` | `feat: add upload and redaction screen` · `feat: add review screen` · `feat: add insights dashboard` · `feat: edit and delete saved receipts` · `perf: speed up saving and sending receipts` · `docs: mark app as done` |
| 9 | `feat/demo` | `feat: add demo mode` · `docs: write readme` · `docs: describe the use of AI precisely` · `docs: correct wording about receipt labels` |

בכל משימה כותבים את הבדיקות והקוד של commit אחד, ורק אז עוברים לבא.

## מקרים שקל לפספס

1. צילום מסובב מהטלפון: מיושר לפי נתוני הצילום (משימה 2).
2. סכום לא קריא: נשאר ריק ומסומן לבדיקה, ולא מנוחש (משימה 3).
3. זיכוי עם סכום שלילי: מתקבל, ומקטין את ההוצאה (משימה 3).
4. תקלה בשירות או תשובה שאינה JSON תקין: הודעה ברורה, בלי לאבד קבלות אחרות (משימה 4).
5. חודש בלי נתונים: לא מוצג אחוז שינוי (משימה 7).

## משימה 1: שלד ומבנה הנתונים

**קבצים:** `pyproject.toml`, `.gitignore`, `src/receipts/models.py`, `tests/test_models.py`

**מספק:** `Item(name: str, qty: float | None, total_agorot: int | None, category: str)`; `Receipt(id: str, store: str | None, date: date | None, items: list[Item], discount_agorot: int = 0, total_agorot: int | None)`; `load_label(path: Path) -> Receipt`. `qty` ו-`total_agorot` של פריט הם שדות חובה, ללא ברירת מחדל, אך ערכם יכול להיות `None` כשלא נקרא.

- [x] לפני הענף הראשון: ליצור `.gitignore` שחוסם את `data/`, `.env` ו-`.venv/`, להריץ `git init -b main`, ולבצע את ה-commit הראשון.
- [x] לכתוב בדיקה שנכשלת:

```python
def test_label_roundtrip(tmp_path):
    r = Receipt(id="r1", store="מכולת", date=date(2026, 12, 1),
                items=[Item(name="חלב", qty=2, total_agorot=1420, category="מזון")],
                total_agorot=1420)
    p = tmp_path / "r1.json"
    p.write_text(r.model_dump_json(), encoding="utf-8")
    assert load_label(p) == r

def test_unknown_category_rejected():
    with pytest.raises(ValidationError):
        Item(name="x", qty=1, total_agorot=1, category="שונות")

def test_unread_item_values_are_explicit_none():
    item = Item(name="x", qty=None, total_agorot=None, category="אחר")
    assert item.qty is None
    assert item.total_agorot is None

def test_item_values_are_required():
    with pytest.raises(ValidationError):
        Item(name="x", category="אחר")
```

- [x] לממש ב-pydantic, להריץ `pytest tests/test_models.py`, ולבצע את ה-commits שבטבלה.
- [x] לצלם 10 קבלות ל-`data/raw/`, ולתייג אותן ב-`data/labels/<id>.json`.

## משימה 2: הכנת תמונה והשחרה

**קבצים:** `src/receipts/image_prep.py`, `src/receipts/redact.py`, `tests/test_images.py`

**מספק:** `prepare(src: Path) -> Image`; `redact(img: Image, boxes: list[tuple[int, int, int, int]], dst: Path) -> None`

המשתמש מסמן ידנית את האזורים להשחרה. זיהוי אוטומטי עלול לפספס פרט אישי.

- [x] לכתוב בדיקות שנכשלות:

```python
def test_redacted_pixels_are_black_and_metadata_removed(tmp_path):
    img = Image.new("RGB", (100, 100), "white")
    redact(img, [(10, 10, 30, 30)], tmp_path / "a.png")
    out = Image.open(tmp_path / "a.png")
    assert out.getpixel((20, 20)) == (0, 0, 0)
    assert out.getpixel((50, 50)) == (255, 255, 255)
    assert not out.getexif()

def test_rotated_phone_photo_is_upright(tmp_path):
    img = Image.new("RGB", (200, 100))
    exif = img.getexif(); exif[274] = 6
    img.save(tmp_path / "r.jpg", exif=exif)
    out = prepare(tmp_path / "r.jpg")
    assert out.height > out.width
```

- [x] לממש: יישור לפי EXIF, חיתוך לגבולות הקבלה כשהם מזוהים, ושיפור ניגודיות. אם הגבולות לא זוהו, התמונה נשארת שלמה.
- [x] להריץ `pytest tests/test_images.py`, ולבצע את ה-commits שבטבלה.

## משימה 3: בדיקה עצמית

**קבצים:** `src/receipts/checks.py`, `tests/test_checks.py`

**מספק:** `check(r: Receipt, existing: list[Receipt], today: date) -> list[str]`. רשימה ריקה פירושה שהקבלה תקינה. הקודים: `total_mismatch`, `missing_field`, `bad_date`, `duplicate`. קבלה עם `items` ריק תקינה במבנה, אבל אי אפשר לאמת את הסכום שלה: היא מקבלת `missing_field`, והשוואת הסכומים לא רצה. תאריך עתידי, או תאריך שקדם ל-`today` ביותר מ-730 ימים, מקבל `bad_date`.

- [x] לכתוב בדיקות שנכשלות. `make(...)` היא פונקציית עזר בקובץ הבדיקה, שמחזירה קבלה תקינה עם השינויים המבוקשים:

```python
T = date(2026, 12, 23)

def test_discount_and_tolerance():
    assert check(make(items=[1250, 890], discount=100, total=2040), [], T) == []
    assert check(make(items=[1250, 890], discount=100, total=2050), [], T) == []
    assert check(make(items=[1250, 890], discount=100, total=2051), [], T) == ["total_mismatch"]

def test_missing_total_is_flagged():
    assert check(make(items=[500], total=None), [], T) == ["missing_field"]

def test_missing_item_price_skips_total_comparison():
    r = make(items=[500], total=500)
    r.items[0].total_agorot = None
    assert check(r, [], T) == ["missing_field"]

def test_receipt_without_items_skips_total_comparison():
    assert check(make(items=[], total=8550), [], T) == ["missing_field"]

def test_refund_is_valid():
    assert check(make(items=[-500], total=-500), [], T) == []

def test_future_date():
    assert check(make(items=[500], total=500, date=date(2027, 1, 1)), [], T) == ["bad_date"]

def test_receipt_older_than_two_years_is_flagged():
    assert check(make(items=[500], total=500, date=date(2006, 12, 1)), [], T) == ["bad_date"]

def test_receipt_from_last_year_is_valid():
    assert check(make(items=[500], total=500, date=date(2025, 12, 1)), [], T) == []

def test_same_store_date_total_is_duplicate():
    a, b = make(id="a", items=[500], total=500), make(id="b", items=[500], total=500)
    assert check(b, [a], T) == ["duplicate"]
```

- [x] לממש, להריץ `pytest tests/test_checks.py`, ולבצע את ה-commits שבטבלה. קבלה כפולה רק מסומנת, ולא נמחקת.

## משימה 4: חילוץ במודל ראייה-שפה

**קבצים:** `src/receipts/extractors/base.py`, `src/receipts/extractors/vlm.py`, `src/receipts/extractors/costs.py`, `src/receipts/extract.py`, `src/receipts/prices.json`, `.env.example`, `tests/conftest.py`, `tests/test_extractors.py`, `tests/test_costs.py`, `tests/test_vlm.py`, `tests/test_extract.py`

**מספק:** `Extractor` עם `extract(image: Path) -> Extraction`; `Extraction(receipt: Receipt, seconds: float, cost_usd: float)`; `ExtractionError`; `VlmExtractor(client, model: str)`; הפקודה `python -m receipts.extract r1`, או `--all`

**החלטות:**

- **שירות:** Gemini API במסלול בתשלום, עם ה-SDK הרשמי `google-genai`. מודל ברירת המחדל הוא `gemini-3.5-flash-lite`, ואפשר להחליף אותו ב-`--model`.
- **תנאי השירות (נבדקו ב-24.12.2026):** במסלול בתשלום התוכן לא משמש לשיפור המוצרים. הוא נשמר לזמן מוגבל, שאורכו לא מצוין, לאיתור שימוש אסור ולדרישות חוק.
- **מפתח:** `GEMINI_API_KEY` בקובץ `.env`. המפתח לא מודפס ולא נכתב ללוג.
- **רשת:** `truststore` סומך על האישורים של Windows, כי המחשב מאחורי נטפרי. אימות האישורים תמיד פעיל.
- **פלט:** JSON מובנה לפי `Receipt`, בלי `id`, שנקבע משם הקובץ. ערך לא קריא הוא `null`, וקבלה בלי פירוט מחזירה `items` ריק. שם פריט לא יכול להיות `null`, ולכן פריט ששמו לא קריא נקרא "לא קריא" ומקבל `qty=null`, כדי שהקבלה תסומן לבדיקה.
- **תמונה:** נשלח עותק JPEG בלי נתוני צילום, עם צלע ארוכה של עד 3072 פיקסלים ובאיכות 85. האיכות ירדה מ-95 ל-85 במשימה 8. 11 קבלות הפיתוח חולצו שוב, והסכום, התאריך, החנות והפריטים לא השתנו.
- **עלות:** מחושבת מהטוקנים שהשירות מדווח, כולל ניסיון שנכשל, לפי המחירים ב-`src/receipts/prices.json`. מודל בלי מחיר נדחה. כל קריאה נרשמת ב-`data/results/costs.jsonl`, וב-5 דולר לא נשלחת קריאה חדשה.
- **תקלות:** ניסיון חוזר אחד על תקלת רשת, עומס או תשובה לא תקינה, ואז `ExtractionError`. בקשה שהשירות דחה, למשל בגלל מפתח שגוי, לא נשלחת שוב. כישלון בקבלה אחת לא עוצר את האחרות.

- [x] לפני השליחה הראשונה: לבחור שירות, לקרוא את תנאי שמירת הנתונים שלו, ולהגדיר תקרת הוצאה של 5 דולר. לא להשתמש במסלול שבו התוכן משמש לשיפור המוצרים.
- [x] לכתוב בדיקות שנכשלות, עם לקוח מדומה וללא רשת:

```python
def test_refuses_unredacted_file(fake_client, tmp_path):
    with pytest.raises(ValueError):
        VlmExtractor(fake_client, "m").extract(tmp_path / "raw" / "r1.png")
    assert fake_client.calls == 0

def test_invalid_json_raises_extraction_error(fake_client, redacted_png):
    fake_client.reply = "לא הצלחתי לקרוא"
    with pytest.raises(ExtractionError):
        VlmExtractor(fake_client, "m").extract(redacted_png)
    assert fake_client.calls == 2
```

- [x] לממש: ניסיון חוזר אחד, ואז `ExtractionError`. ההנחיה למודל דורשת JSON לפי מבנה `Receipt`, ו-`null` לכל ערך לא קריא. לבצע את ה-commits שבטבלה.
- [x] להריץ על 10 הקבלות, ולשמור את התוצאות ב-`data/results/vlm/`.

**תוצר שאפשר להראות:** טבלה מ-11 קבלות פיתוח, מהן 4 שנוצרו במחשב.

## משימה 5: קו בסיס עם Tesseract

**קבצים:** `src/receipts/extractors/tesseract.py`, `src/receipts/extract.py`, `tests/test_tesseract.py`, `tests/test_extract.py`, `tests/conftest.py`

**מספק:** `parse_text(text: str, id: str) -> Receipt`; `TesseractExtractor.extract(image: Path) -> Extraction`; האפשרות `--method vlm|tesseract` בפקודה `python -m receipts.extract`

**החלטות:**

- **קלט ופלט:** אותן תמונות מ-`data/redacted/`, בשפות `heb+eng` ועם `cost_usd=0`. התוצאות נשמרות ב-`data/results/tesseract/`.
- **כללים:** פשוטים וכלליים, בלי התאמה לקבלה מסוימת, כדי שההשוואה תהיה הוגנת.
- **ערך שלא זוהה:** נשאר `null`.
- **כמות:** אותו כלל כמו במודל ובתיוגים. אין בשורה תבנית של כמות x מחיר: `qty=1`. יש תבנית כזו, אבל אי אפשר לדעת מה הכמות: `qty=None`.
- **התקנה חסרה:** אם Tesseract, `heb` או `eng` חסרים, מוצגת הודעה ברורה. הבדיקות לא תלויות בהתקנה.

- [x] להתקין Tesseract עם חבילת השפה `heb`, ולוודא ש-`tesseract --list-langs` מציג אותה.
- [x] לכתוב בדיקה שנכשלת:

```python
def test_parse_simple_receipt():
    r = parse_text("מכולת השכונה\n01/12/2026\nחלב 7.10\nלחם 8.90\nסה\"כ 16.00", "r1")
    assert (r.store, r.date, r.total_agorot) == ("מכולת השכונה", date(2026, 12, 1), 1600)
    assert [i.total_agorot for i in r.items] == [710, 890]
```

- [x] לממש עם ביטויים רגולריים. כל הפריטים מקבלים קטגוריה "אחר". להריץ את הבדיקה ולבצע את ה-commits שבטבלה.

## משימה 6: מדידת דיוק

**קבצים:** `src/receipts/evaluate.py`, `src/receipts/split.py`, `src/receipts/extract.py`, `tests/test_evaluate.py`, `tests/test_split.py`, `tests/test_extract.py`, `reports/accuracy.md`

**מספק:** `score(preds: dict[str, Receipt | None], labels: dict[str, Receipt], flags: dict[str, list[str]]) -> Scores`, עם השדות `total_acc`, `date_acc`, `store_acc`, `item_precision`, `item_recall`, `category_acc`, `caught_errors`, `false_alarms`; הפקודה `python -m receipts.evaluate --split dev|test`; האפשרות `--split` בפקודה `python -m receipts.extract`

`false_alarms` הוא אחוז הקבלות שנקראו נכון ובכל זאת סומנו לבדיקה. הוא משלים את `caught_errors`: בלעדיו, שיטה שמסמנת כל קבלה הייתה נראית מושלמת. שני המדדים משתמשים באותה הגדרה של קבלה שגויה, וכל קבלה נספרת באחד מהם בלבד.

**קבלה שגויה** היא קבלה שהחילוץ שלה נכשל, או שיש בה טעות בחנות, בתאריך, בסכום הכולל או בפריטים (פריט שהוחמץ, הומצא או נקרא לא נכון). טעות בקטגוריה לא נחשבת, כי היא נמדדת בנפרד ב-`category_acc`.

- **השוואת שמות:** מתעלמים מרווחים, פיסוק וגרשיים, ואז מודדים דמיון (`difflib`). שם נכון אם הדמיון הוא 80% לפחות.
- **שם חנות:** נכון גם אם שם אחד מוכל בשני כמילים שלמות, למשל בגלל שם סניף.
- **פריט:** נכון רק אם גם המחיר, גם הכמות וגם השם נכונים.
- **חילוץ שחסר או נכשל:** שגוי בכל המדדים. הוא לא נחשב טעות שנתפסה, כי הבדיקה העצמית לא ראתה אותו, והטבלה מציגה כמה כאלה היו.
- **`category_acc`:** נמדד רק על פריטים שנקראו נכון.
- **מדד שאין לו על מה להימדד:** מוצג "לא רלוונטי", לא 0 ולא 100%.

**חלוקת הקבלות:** `data/split.json` מכיל את הרשימות `dev`, `test` ו-`synthetic` (קבלות שנוצרו במחשב, רק ב-`dev`). קבלה שלא מופיעה בו גורמת לשגיאה. `extract --all` מריץ רק את `dev`, וקבלות `test` רצות רק עם `--split test`.

**הטבלה:** נוצרת מתוצאות שמורות, בלי קריאה לשירות, ולא כוללת שמות או סכומים מהקבלות.

- [x] לכתוב בדיקות שנכשלות:

```python
def test_failed_extraction_counts_as_wrong(label):
    assert score({"r1": None}, {"r1": label}, {}).total_acc == 0

def test_caught_errors_is_share_of_wrong_receipts_flagged(two_wrong, labels):
    s = score(two_wrong, labels, {"r1": ["total_mismatch"], "r2": []})
    assert s.caught_errors == 0.5

def test_false_alarms_is_share_of_correct_receipts_flagged(two_correct, labels):
    s = score(two_correct, labels, {"r1": ["missing_field"], "r2": []})
    assert s.false_alarms == 0.5
```

- [x] לממש לפי ההגדרות שלמעלה.

הצעדים הבאים ייעשו בענף `docs/accuracy-report`, כשיהיו 20 קבלות בדיקה. בינתיים ממשיכים למשימה 7.

- [ ] לצלם ולתייג את 20 קבלות הבדיקה (t1 עד t20), ולקבע את החלוקה ב-`data/split.json` לפני ההרצה הסופית.
- [ ] למחוק תוצאות קודמות של קבלות t מ-`data/results/vlm/` ומ-`data/results/tesseract/`, כדי שתוצאה ישנה לא תיספר במקום חילוץ שנכשל.
- [ ] להריץ את שתי השיטות על 20 קבלות הבדיקה, ולכתוב ב-`reports/accuracy.md` טבלה, עלות, זמן וחמישה כישלונות מוסברים, וגם כמה קבלות היו בכל קבוצה וכמה מהן נוצרו במחשב. לבצע את ה-commits שבטבלה.

**תוצר שאפשר להראות:** טבלת השוואה בין השיטות.

## משימה 7: שמירה ותובנות

**קבצים:** `src/receipts/storage.py`, `src/receipts/insights.py`, `src/receipts/phrasing.py`, `src/receipts/names.py`, `tests/test_storage.py`, `tests/test_insights.py`, `tests/test_phrasing.py`

**מספק:** `Store(path)` עם `save(r, flags)`, `approve(id)`, `approved() -> list[Receipt]`, `pending() -> list[tuple[Receipt, list[str]]]`; `Insight(kind: str, text: str, numbers: list[float], receipt_ids: list[str])`; `insights(rs: list[Receipt], today: date) -> list[Insight]`; `phrase(i: Insight, llm=None) -> str`

**שמירה:** בסיס הנתונים נמצא ב-`data/receipts.db`. שמירה חוזרת של קבלה מעדכנת אותה ואת הסימונים שלה, ולא מוסיפה עותק.

**כללי התובנות:**

- **`monthly_change`:** לכל קטגוריה, החודש האחרון שהסתיים לפני `today` לעומת החודש שלפניו. חודש שעוד לא הסתיים לא משתתף, כדי שלא ייראה כירידה. אם אחד משני החודשים ריק, בכלל או בקטגוריה הזו, לא מוצג אחוז שינוי.
- **`price_increase`:** המחיר ליחידה בשני ימי הקנייה האחרונים של אותו מוצר באותה חנות.
- **`store_comparison`:** המחיר האחרון ליחידה בכל חנות, הזולה ביותר לעומת היקרה ביותר.
- **`outlier`:** קבלה מעל פי 2 מהחציון של החנות, כשיש לפחות 3 קבלות. זיכויים לא נכללים בחציון.
- **שמות:** מנורמלים כמו ב-`evaluate.py` (המודול המשותף `names.py`), אבל אחרי הנרמול נדרשת זהות מלאה. דמיון של 80% היה מאחד מוצרים שונים, כמו חלב 1% וחלב 3%.
- **פריט ללא מחיר** (`total_agorot=None`): לא משתתף בחישובי התובנות.
- **פריט ללא כמות** (`qty=None`): לא משתתף ב-`price_increase` וב-`store_comparison`, כי אי אפשר לחשב לו מחיר ליחידה.
- **פריטים בשם "כללי", "פריט כללי" או "לא קריא":** לא משתתפים בשניהם, כי השם לא מזהה מוצר, אבל כן נכללים ב-`monthly_change`.

**ניסוח:** ברירת המחדל היא התבנית הקבועה, ונתוני הוצאות לא נשלחים לשירות. ניסוח במודל הוא אופציונלי וכבוי, ופועל רק כשמעבירים `llm` ל-`phrase`. אם הופיע בתשובה מספר שלא חושב, מוצגת התבנית.

**מגבלות ידועות:**

- השינוי החודשי מחושב ממחירי הפריטים לפני הנחות, כי ההנחה רשומה על הקבלה כולה ולא על קטגוריה. קבלה בלי פירוט פריטים לא נכללת בו.
- הגנת המספרים בניסוח מזהה ספרות, אבל לא מספרים במילים ("שלושים אחוז") ולא היפוך כיוון ("ירידה" במקום "עלייה"). זה חשוב רק אם יופעל ניסוח במודל.

- [x] לכתוב בדיקות שנכשלות:

```python
T = date(2027, 1, 15)

def test_monthly_change(nov_100_dec_130):
    i = next(x for x in insights(nov_100_dec_130, T) if x.kind == "monthly_change")
    assert i.numbers == [30]
    assert set(i.receipt_ids) == {"nov", "dec"}

def test_no_change_without_previous_month(only_december):
    assert all(x.kind != "monthly_change" for x in insights(only_december, T))

def test_flagged_receipt_excluded_until_approved(store, receipt):
    store.save(receipt, ["total_mismatch"])
    assert store.approved() == []
    store.approve(receipt.id)
    assert store.approved() == [receipt]

def test_invented_number_falls_back_to_template(insight_30):
    assert phrase(insight_30, llm=lambda _: "עלייה של 45%") == insight_30.text

def test_unpriced_item_does_not_change_insights(receipts_with_all_kinds, T):
    expected = insights(receipts_with_all_kinds, T)
    assert {x.kind for x in expected} == {
        "monthly_change", "price_increase", "store_comparison", "outlier"}
    with_unpriced = [
        r.model_copy(update={"items": r.items + [
            r.items[0].model_copy(update={"total_agorot": None})]})
        for r in receipts_with_all_kinds]
    assert insights(with_unpriced, T) == expected

def test_item_without_qty_is_excluded_from_price_insights(receipts_with_all_kinds, T):
    without_qty = [
        r.model_copy(update={"items": [
            i.model_copy(update={"qty": None}) for i in r.items]})
        for r in receipts_with_all_kinds]
    assert {x.kind for x in insights(without_qty, T)} == {"monthly_change", "outlier"}

@pytest.mark.parametrize("name", ["כללי", "פריט כללי"])
def test_generic_item_is_excluded_from_price_insights(receipts_with_all_kinds, name):
    generic = [
        r.model_copy(update={"items": [
            i.model_copy(update={"name": name}) for i in r.items]})
        for r in receipts_with_all_kinds]
    assert {x.kind for x in insights(generic, T)} == {"monthly_change", "outlier"}
```

- [x] לממש את ארבעת הסוגים לפי הכללים שלמעלה.
- [x] להריץ `pytest`, ולבצע את ה-commits שבטבלה.

## משימה 8: ממשק

**קבצים:** `app.py`, `.streamlit/config.toml`, `src/receipts/ui/` (`upload.py`, `marking.py`, `review.py`, `dashboard.py`, `navigation.py`, `values.py`), `tests/test_app.py`, `tests/test_ui_values.py`

שלושה מסכים: העלאה והשחרה, קבלות לבדיקה, ולוח תובנות. הממשק מיושר לימין.

כללים:

- הסימון על התמונה נעשה עם `streamlit-drawable-canvas`.
- לפני השליחה מוצג קובץ ה-JPEG המדויק שיישלח. האישור מתאפס בכל שינוי בסימונים, וכל לחיצה שולחת פעם אחת.
- המקור הלא מושחר נשאר בזיכרון בלבד. Streamlit שומר כברירת מחדל קבצים מעל 1MB בקובץ זמני, ולכן הסף הועלה מעל גודל ההעלאה המותר.
- התמונות המושחרות נשמרות ב-`data/redacted/app/` עם מזהה `app-...`. הן לא חלק מקבלות הפיתוח והבדיקה.
- קובץ ששמו כשם קבלת בדיקה (t1, t2 וכן הלאה) נדחה. הזיהוי הוא לפי שם הקובץ בלבד.
- כל תיקון נבדק מחדש. אפשר לאשר בכל זאת רק סימונים שכבר הוצגו.
- במסך "קבלות לבדיקה" אפשר לעבור בין "ממתינות" ל"כל הקבלות", ולערוך גם קבלה מאושרת, כי הבדיקה העצמית לא תופסת טעויות בשמות. אחרי שמירה הקבלה נבדקת שוב: בלי סימונים היא נשארת מאושרת, ועם סימונים היא עוברת להמתנה, גם אם אושרה בעבר בכל זאת.
- מחיקת קבלה דורשת אישור נפרד. נמחקות הרשומה והתמונה המושחרת שב-`data/redacted/app/`, ושום קובץ אחר.
- אחרי חילוץ בלי סימונים מוצגים החנות, התאריך והסכום, עם "כדאי לוודא שהשמות נכונים" וקישור לעריכה.
- הגרף מחושב ממחירי הפריטים לפני הנחות, ולכן יכול להיות שונה מסך ההוצאות.

- [x] לכתוב בדיקה עם `streamlit.testing.v1.AppTest`: האפליקציה עולה בלי שגיאה גם כשאין קבלות, ומציגה "עדיין אין קבלות".
- [x] לממש: השליחה לחילוץ נפתחת רק אחרי שהמשתמש מאשר שהפרטים האישיים הושחרו. תיקון ידני נשמר ונבדק מחדש: אם אין סימונים הקבלה מאושרת, ואם נשארו, המשתמש יכול לאשר בכל זאת. לחיצה על תובנה מציגה את הקבלות שלה.
- [x] להוסיף עריכה של קבלה מאושרת ומחיקת קבלה.
- [x] לבצע את ה-commits שבטבלה.
- [x] לעבור ידנית על המסלול כולו עם 3 קבלות.
- [x] לקצר את השמירה והשליחה: PNG עם `compress_level=1`, JPEG באיכות 85, והצגת השלב הנוכחי.

## משימה 9: אריזה לתיק העבודות

**קבצים:** `demo/` (`generate.py`, `receipts.json`, `images/`, `before.jpg`, `streamlit_app.py`, `requirements.txt`, `.streamlit/config.toml`), `src/receipts/ui/` (`source.py`, `how.py`), `tests/test_demo.py`, `README.md`

כללים:

- כל נתוני ההדגמה בדויים ונוצרים ב-`python demo/generate.py`. התוצאות נכתבו מראש ולא חולצו במודל, וזה כתוב במסך "איך זה עובד".
- התאריך בהדגמה קבוע: 30.11.2026.
- לכל מבקר עותק משלו של הנתונים, בזיכרון בלבד. רענון הדף מאפס אותו.
- בהדגמה מסך ההעלאה והחבילות שהוא צריך לא נטענים כלל.
- קובץ הכניסה לפריסה הוא `demo/streamlit_app.py`. ההגדרות והתלויות שלידו גוברות על אלה שבשורש, ולכן רק בפריסה הכתובת פתוחה לרשת. הרצה מקומית של ההדגמה: `DEMO=1` עם `app.py`, שנשארת ב-`localhost`.

- [x] ליצור ב-`demo/` עשר קבלות לדוגמה עם חנויות בדויות ותוצאות שמורות.
- [x] להוסיף מצב הדגמה: `DEMO=1` טוען את `demo/`, ומסתיר את ההעלאה ואת השימוש בשירות. לבדוק ב-`AppTest` שאין בו רכיב העלאה.
- [x] לכתוב `README.md`: הבעיה, תמונת מסך, ההחלטות, הפרטיות, המגבלות והרצה מקומית. במקום טבלת הדיוק כתוב שהמדידה עוד לא הושלמה.
- [ ] להוסיף ל-`README.md` את טבלת הדיוק, כמה קבלות היו בכל קבוצה וכמה מהן נוצרו במחשב. ייעשה בענף `docs/accuracy-report`.
- [ ] לוודא ש-`git ls-files data .env` לא מחזיר דבר, ואז להעלות ל-GitHub ולפרסם את ההדגמה.
- [ ] לצלם סרטון הדגמה קצר.

## אחרי זה: וידאו

חילוץ מסרטון שעובר מעל כמה קבלות יקבל תוכנית נפרדת אחרי משימה 9. הוא ישתמש ב-`VlmExtractor` וב-`check` הקיימים.
