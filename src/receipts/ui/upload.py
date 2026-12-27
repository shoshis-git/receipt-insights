"""Screen 1: upload a photo, black out personal details and send it for extraction."""
import base64
import io
import math
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from uuid import uuid4

import streamlit as st
from PIL import Image
from starlette.formparsers import MultiPartParser
from streamlit.runtime.scriptrunner import RerunException, StopException

from receipts.checks import check
from receipts.extractors.base import ExtractionError
from receipts.extractors.costs import (
    BUDGET_USD,
    BudgetExceededError,
    CostLedger,
    UnknownPriceError,
)
from receipts.extractors.vlm import (
    MAX_SIDE,
    REDACTED_DIR,
    MissingKeyError,
    VlmExtractor,
    create_client,
    encode_for_service,
)
from receipts.image_prep import prepare
from receipts.models import Receipt
from receipts.redact import Box, black_out, redact
from receipts.storage import Store
from receipts.ui.marking import mark_rectangles
from receipts.ui.navigation import edit_receipt
from receipts.ui.values import plain, show_money

APP_IMAGES_DIR = REDACTED_DIR / "app"  # a subfolder, so extract --all skips it
CANVAS_WIDTH = 700
SCROLL_HINT = "אם רואים רק חלק מהקבלה, יש לגלול בתוך התמונה."
SAVING = "שומר את התמונה המושחרת..."
SENDING = "שולח ל-Gemini ומחכה לתשובה..."
CHECKING = "בודק את הקבלה..."
TEST_RECEIPT = re.compile(r"t\d+", re.IGNORECASE)


@dataclass
class Upload:
    """One photo on the screen. The unredacted image is kept only in memory."""

    file_id: str
    image: Image.Image
    id: str = field(default_factory=lambda: f"app-{uuid4().hex[:12]}")
    canvas_boxes: list[dict] = field(default_factory=list)
    canvas_version: int = 0
    initial_boxes: list[dict] = field(default_factory=list)  # fixed for each version
    attempt: int = 0
    error: str | None = None
    receipt: Receipt | None = None
    flags: list[str] | None = None  # set once the receipt was extracted and saved

    def __post_init__(self) -> None:
        self.canvas_size = (
            min(CANVAS_WIDTH, self.image.width),
            max(1, round(self.image.height * min(1, CANVAS_WIDTH / self.image.width))),
        )
        self.canvas_image = encode_for_service(self.image.resize(self.canvas_size))
        self._jpeg: tuple[list[Box], bytes] | None = None

    @property
    def boxes(self) -> list[Box]:
        """The marks in pixels of the image, rounded outwards."""
        scale = self.image.width / self.canvas_size[0]
        return [
            (
                math.floor(box["left"] * scale) - 1,
                math.floor(box["top"] * scale) - 1,
                math.ceil((box["left"] + box["width"]) * scale) + 1,
                math.ceil((box["top"] + box["height"]) * scale) + 1,
            )
            for box in self.canvas_boxes
        ]

    @property
    def jpeg(self) -> bytes:
        """The bytes that will be sent."""
        boxes = self.boxes
        if self._jpeg is None or self._jpeg[0] != boxes:
            self._jpeg = (boxes, encode_for_service(black_out(self.image, boxes)))
        return self._jpeg[1]

    def restart_canvas(self, boxes: list[dict]) -> None:
        self.canvas_boxes = boxes
        self.initial_boxes = boxes
        self.canvas_version += 1


def keep_uploads_in_memory() -> None:
    """Without this, an upload above 1 MB passes through a temporary file on disk."""
    limit_mb = st.get_option("server.maxUploadSize") + 1
    MultiPartParser.spool_max_size = limit_mb * 1024 * 1024


def page() -> None:
    st.header("העלאה והשחרה", anchor=False)
    state = st.session_state
    file = st.file_uploader(
        "צילום של קבלה (JPG או PNG, עד 30MB)",
        type=["jpg", "jpeg", "png"],
        key=f"file-{state.get('upload_round', 0)}",
    )
    if file is None:
        state.pop("upload", None)
        return
    upload = state.get("upload")
    if upload is None or upload.file_id != file.file_id:
        state.pop("upload", None)
        upload = _open(file)
        if upload is None:
            return
        state["upload"] = upload

    if upload.flags is not None:
        _show_result(upload)
        return
    _mark(upload)
    _review_and_send(upload)


def _open(file) -> Upload | None:
    if TEST_RECEIPT.fullmatch(Path(file.name).stem):
        st.error("זו אחת מקבלות הבדיקה (t). הן שמורות למדידת הדיוק ולא נטענות לממשק.")
        return None
    try:
        with st.spinner("מכין את התמונה..."):
            image = prepare(io.BytesIO(file.getvalue()))
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        st.error("לא ניתן לפתוח את התמונה. אפשר לנסות קובץ JPG או PNG אחר.")
        return None
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    return Upload(file.file_id, image)


def _mark(upload: Upload) -> None:
    st.subheader("1. סימון פרטים אישיים", anchor=False)
    st.write(
        "יש לגרור מלבן מעל כל שם, טלפון, מספר חבר מועדון וספרות כרטיס. "
        f"אפשר לסמן כמה מלבנים שרוצים. {SCROLL_HINT}"
    )
    upload.canvas_boxes = mark_rectangles(
        upload.canvas_image,
        upload.canvas_size,
        upload.initial_boxes,
        key=f"canvas-{upload.id}-{upload.canvas_version}",
    )

    undo, clear, _ = st.columns([1, 1, 3])
    empty = not upload.canvas_boxes
    if undo.button("ביטול הסימון האחרון", disabled=empty):
        upload.restart_canvas(upload.canvas_boxes[:-1])
        st.rerun()
    if clear.button("ניקוי כל הסימונים", disabled=empty):
        upload.restart_canvas([])
        st.rerun()


def _review_and_send(upload: Upload) -> None:
    st.subheader("2. בדיקה ושליחה", anchor=False)
    st.write(f"זו התמונה המדויקת שתישלח. {SCROLL_HINT}")
    full_size = st.toggle("הצגה בגודל מלא")
    # st.image would shrink a wide image, so the bytes are shown directly.
    encoded = base64.b64encode(upload.jpeg).decode("ascii")
    width = "none" if full_size else "100%"
    st.html(
        '<div class="sent-image"><img alt="התמונה שתישלח" '
        f'style="max-width: {width}" src="data:image/jpeg;base64,{encoded}"></div>'
    )

    state = st.session_state
    reviewed = (upload.id, tuple(upload.boxes))
    if state.get("reviewed") != reviewed:
        state["reviewed"] = reviewed
        state["confirmed"] = False
    confirmed = st.checkbox("בדקתי שכל הפרטים האישיים מושחרים", key="confirmed")
    st.caption(
        "התמונה תישלח ל-Gemini, שירות חיצוני של Google. "
        f"העלות עד כה: {CostLedger().spent_usd():.4f}$ מתוך תקרה של {BUDGET_USD:.2f}$."
    )
    # A new key after every attempt, so that a double click cannot send twice.
    clicked = st.button(
        "שליחה ל-Gemini",
        type="primary",
        disabled=not confirmed,
        key=f"send-{upload.id}-{upload.attempt}",
    )
    if clicked and confirmed:
        stages = Stages(st.status(SAVING))
        _send(upload, stages.show)
        stages.finish()
        st.rerun()
    if upload.error:
        st.error(upload.error)


class Stages:
    """Shows the current stage without letting Streamlit stop the run in the middle.

    Any Streamlit call may stop the run, for example after a second click. During
    sending that would lose a paid answer, so the interruption waits for finish().
    """

    def __init__(self, status):
        self._status = status
        self._interruption: RerunException | StopException | None = None

    def show(self, label: str) -> None:
        for _ in range(2):  # an interrupted update was not shown
            try:
                self._status.update(label=label)
                return
            except (RerunException, StopException) as interruption:
                self._interruption = interruption

    def finish(self) -> None:
        if self._interruption is not None:
            raise self._interruption


def _send(upload: Upload, show_stage: Callable[[str], None]) -> None:
    """Save the redacted image, send it once and store the result.

    Nothing here calls Streamlit directly, see Stages.
    """
    upload.attempt += 1
    upload.error = None
    path = APP_IMAGES_DIR / f"{upload.id}.png"
    try:
        extractor = VlmExtractor(create_client())
        redact(upload.image, upload.boxes, path)
        show_stage(SENDING)
        receipt = extractor.extract(path).receipt
        show_stage(CHECKING)
        store = Store()
        flags = check(receipt, store.all(), date.today())
        store.save(receipt, flags)
        upload.receipt, upload.flags = receipt, flags
    except (ExtractionError, BudgetExceededError, MissingKeyError, UnknownPriceError) as error:
        upload.error = f"הקבלה לא חולצה. {error}"
    except sqlite3.Error:
        upload.error = "הקבלה חולצה, אבל לא ניתן לשמור אותה ב-data/receipts.db."
    finally:
        if upload.flags is None:
            path.unlink(missing_ok=True)


def _show_result(upload: Upload) -> None:
    if upload.flags:
        st.warning("הקבלה חולצה, והיא ממתינה לבדיקה לפני שתיכנס לתובנות.")
    else:
        st.success("הקבלה חולצה, לא נמצאו בה בעיות, והיא נכנסה לתובנות.")
        # Without flags the store, the date and the total were all read.
        receipt = upload.receipt
        st.markdown(
            f"**{plain(receipt.store)}**, {receipt.date:%d/%m/%Y}, "
            f"סכום כולל: {show_money(receipt.total_agorot)} ₪"
        )
        st.write("כדאי לוודא שהשמות נכונים.")
        st.button("עריכת הקבלה", type="tertiary", on_click=edit_receipt, args=(receipt.id,))
    if st.button("העלאת קבלה נוספת", type="primary"):
        state = st.session_state
        state["upload_round"] = state.get("upload_round", 0) + 1
        del state["upload"]
        st.rerun()
