"""The app: streamlit run app.py"""
import logging

import streamlit as st

from receipts.ui import dashboard, review, upload
from receipts.ui.navigation import REVIEW_PAGE

PAGES = {
    "העלאה והשחרה": upload.page,
    REVIEW_PAGE: review.page,
    "תובנות": dashboard.page,
}

STYLE = """
<style>
.stApp { direction: rtl; }
.stApp, .stApp [data-testid="stMarkdownContainer"], .stApp h1, .stApp h2, .stApp h3,
.stApp [data-testid="stMarkdownContainer"] :is(p, li), .stApp [data-testid="stCaptionContainer"],
.stApp [data-testid="stTable"] :is(th, td) {
    text-align: right !important;
}
.stApp [data-testid="stMarkdownContainer"] ul { padding: 0 1.5rem 0 0; }
.stApp [data-testid="stMarkdownContainer"] li { margin: 0; padding: 0; }
[data-testid="stBaseButton-tertiary"] p { text-decoration: underline; }
/* The chart places its own labels, and an inherited direction makes them overlap. */
[data-testid="stVegaLiteChart"] { direction: ltr; }
.sent-image { max-height: 700px; overflow: auto; border: 1px solid #ccc; }
/* Streamlit has no setting for these English texts. */
[data-testid="InputInstructions"],
[data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
[data-testid="stFileUploaderDropzone"] button p { font-size: 0; }
[data-testid="stFileUploaderDropzone"] button p::after {
    content: "בחירת תמונה";
    font-size: 1rem;
}
</style>
"""


def main() -> None:
    st.set_page_config(page_title="מקבלות לתובנות", page_icon="🧾", layout="wide")
    upload.keep_uploads_in_memory()
    st.html(STYLE)
    st.title("מקבלות לתובנות", anchor=False)
    page = st.radio("מסך", PAGES, horizontal=True, label_visibility="collapsed", key="page")
    try:
        PAGES[page]()
    except Exception:
        # The details may quote a receipt, so they go only to the local terminal.
        logging.getLogger("receipts").exception("The screen failed")
        st.error("משהו השתבש, והפעולה לא הושלמה. אפשר לרענן את הדף ולנסות שוב.")


main()
