"""Where the screens get their data: the files of the user, or the invented demo."""
import json
import os
from datetime import date
from pathlib import Path

import streamlit as st

from receipts.checks import check
from receipts.models import Receipt
from receipts.storage import SessionStore, Store

APP_IMAGES_DIR = Path("data/redacted/app")  # a subfolder, so extract --all skips it
DEMO_DIR = Path(__file__).parents[3] / "demo"
DEMO_TODAY = date(2026, 11, 30)  # fixed, so that the insights do not disappear with time
DEMO_EXAMPLE = "demo-09"  # a misread price, which the self-check catches


def is_demo() -> bool:
    return os.environ.get("DEMO") == "1"


def today() -> date:
    return DEMO_TODAY if is_demo() else date.today()


def store() -> Store:
    """The local database. In the demo, a copy of the data for this visitor only."""
    if not is_demo():
        return Store()
    if "demo_store" not in st.session_state:
        copy = SessionStore()
        for receipt in demo_receipts():
            copy.save(receipt, check(receipt, copy.all(), DEMO_TODAY))
        st.session_state["demo_store"] = copy
    return st.session_state["demo_store"]


def demo_receipts() -> list[Receipt]:
    saved = json.loads((DEMO_DIR / "receipts.json").read_text(encoding="utf-8"))
    return [Receipt.model_validate(receipt) for receipt in saved]


def image_path(id: str) -> Path:
    if is_demo():
        return DEMO_DIR / "images" / f"{id}.jpg"
    return APP_IMAGES_DIR / f"{id}.png"


def delete_image(id: str) -> None:
    if not is_demo():  # all the visitors share the demo images
        image_path(id).unlink(missing_ok=True)
