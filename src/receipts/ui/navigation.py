"""Moving to a chosen receipt from another screen."""
import streamlit as st

REVIEW_PAGE = "קבלות לבדיקה"
WAITING = "ממתינות"
ALL = "כל הקבלות"


def edit_receipt(id: str) -> None:
    """Open the receipt for editing.

    Use as the on_click of a button: the page choice cannot change after it was drawn.
    """
    state = st.session_state
    state["page"] = REVIEW_PAGE
    state["receipts_shown"] = ALL
    state["receipt"] = id
