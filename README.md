# Receipts to Insights

<p dir="rtl">מערכת שקוראת צילומי קבלות בעברית, בודקת את עצמה ומציגה תובנות על ההוצאות. קבלה שלא עברה את הבדיקה ממתינה לאישור, ולא נכנסת לתובנות. הפרטים האישיים מושחרים לפני שהתמונה נשלחת לקריאה, וכל מספר בתובנות מחושב בקוד ולא במודל.</p>

![A receipt that failed the self-check, next to its editing form](docs/images/review.png)

*From the demo, with invented data: a price was misread, so the items do not add up to the total. The receipt waits until someone corrects or approves it.*

## The problem

Hebrew receipts come in many layouts, and photos are often creased or faded. Classic OCR needs rules for every layout. A vision-language model copes with the variety, but it can return a wrong value that looks reasonable.

For spending data, a wrong number shown with confidence is worse than a missing one. So this project does more than read receipts: it checks each result and shows which ones need a person.

## How it works

1. **Prepare.** The photo is turned upright, cropped to the receipt and given more contrast.
2. **Redact.** You mark personal details, and they are blacked out in the pixels. You then see the exact file that will be sent.
3. **Extract.** Gemini returns the store, date, items, discount and total in a fixed schema. A value that cannot be read should come back as `null`, not as a guess.
4. **Check.** Code compares the items, minus the discount, with the total. It also looks for missing fields, unlikely dates and duplicates.
5. **Review.** A receipt with a problem waits. You can correct it, or approve it as it is.
6. **Insights.** Approved receipts produce monthly changes, price increases, comparisons between stores and unusual purchases. Each insight opens the receipts it was computed from.

![Spending by month and category, with the list of insights](docs/images/insights.png)

## Decisions, and why

| Decision | Why |
| --- | --- |
| A vision-language model with checks in code | The model handles different layouts, and the checks catch some of its mistakes. |
| Only code computes numbers | A sum or a percentage written by a model cannot be trusted without computing it again. |
| Flagged receipts stay out of the insights | One misread total can distort a whole month. |
| Money is stored as whole agorot | Decimal fractions cause rounding errors. |
| Tesseract as a baseline | It shows whether the model is worth its cost, on the same receipts. |
| Test receipts are kept apart | Prompts and code are not tuned on the receipts used for the final measurement. |
| A spending limit in code | Each call's cost is recorded, and calls stop when the limit is reached. |

## Accuracy

The measurement on real receipts is not finished yet, so there are no results here. The measuring code is in [`evaluate.py`](src/receipts/evaluate.py), and the results will be added when the test set is complete.

## Privacy

- The unredacted photo stays in memory. It is not written to disk, not even as a temporary file.
- Only redacted images are sent to Gemini, an external Google service, and only after you confirm that you checked them.
- Receipts and insights are stored on your computer, in SQLite.
- The app listens only on `localhost`, and Streamlit's usage statistics are off.
- Real receipts are not in this repository. Everything in `demo/` is invented.
- The demo has no upload, does not call Gemini, and keeps each visitor's changes in a separate copy in memory.

Redaction is manual: the app cannot tell whether you missed something.

## Limitations

- **The self-check does not catch mistakes in names.** A misread store or product passes if the numbers add up. The app reminds you to check the names.
- **Cropping needs a dark background.** On a light table the edges are unclear, and the photo stays uncropped.
- **Monthly insights use prices before discounts,** so they can differ from what was paid.
- The same product counts as one only if its name is printed the same way, apart from spaces and punctuation.
- The app accepts JPG and PNG files, not PDF.
- The interface is in Hebrew only.

## Run it locally

You need Python 3.11 or later. The commands are for PowerShell on Windows.

```powershell
git clone https://github.com/shoshis-git/receipt-insights.git
cd receipt-insights
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

**The demo**, without a key or an account:

```powershell
$env:DEMO = "1"
streamlit run app.py
```

**The full app** needs a Gemini API key, and calls to Gemini may cost money. Copy `.env.example` to `.env` and add your key:

```powershell
Remove-Item Env:DEMO -ErrorAction SilentlyContinue
streamlit run app.py
```

**The tests** use invented data and do not access the network:

```powershell
pytest
```

The Tesseract baseline is optional. It needs a separate installation of Tesseract with the `heb` language pack.

<details>
<summary>Deploying the demo to Streamlit Community Cloud</summary>

Choose `demo/streamlit_app.py` as the main file and Python 3.11 or later. No secrets are needed. The settings and the short `requirements.txt` next to that file take precedence over those in the root folder. Do not deploy the root `app.py`: it is the full app, meant for one person on their own computer.

Community Cloud turns on Streamlit's usage statistics, whatever the settings here say.

</details>

## How it was built

The code and its automated tests were written with the help of AI tools. I made the decisions, tested the app by hand, and approved the labels against the original receipts. Some labels were first drafted with an AI assistant.
