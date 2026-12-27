"""Moving to a chosen receipt from another screen."""
import streamlit as st

REVIEW_PAGE = "קבלות לבדיקה"
WAITING = "ממתינות"
ALL = "כל הקבלות"
NO_RECEIPTS = "עדיין אין קבלות. אפשר להוסיף קבלה במסך העלאה והשחרה."
NO_DEMO_RECEIPTS = "לא נשארו קבלות. רענון הדף מחזיר את נתוני ההדגמה."


def edit_receipt(id: str) -> None:
    """Open the receipt for editing.

    Use as the on_click of a button: the page choice cannot change after it was drawn.
    """
    state = st.session_state
    state["page"] = REVIEW_PAGE
    state["receipts_shown"] = ALL
    state["receipt"] = id
