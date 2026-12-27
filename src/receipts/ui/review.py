"""Screen 2: correct or approve the receipts that did not pass the self-check."""
from collections.abc import Callable
from datetime import date
from typing import TypeVar, get_args

import streamlit as st

from receipts.checks import MAX_AGE_DAYS, check
from receipts.models import Item, Receipt
from receipts.storage import Store
from receipts.ui.upload import APP_IMAGES_DIR
from receipts.ui.values import (
    parse_money,
    parse_quantity,
    plain,
    show_money,
    show_quantity,
)

CATEGORIES = get_args(Item.model_fields["category"].annotation)
FLAGS = {
    "total_mismatch": "סכום הפריטים פחות ההנחה לא מתאים לסכום הכולל.",
    "missing_field": "חסר ערך: חנות, תאריך, סכום כולל, פריטים, או כמות או מחיר של פריט.",
    "bad_date": f"התאריך לא הגיוני: הוא עתידי, או ישן ביותר מ-{MAX_AGE_DAYS} ימים.",
    "duplicate": "קבלה עם אותם חנות, תאריך וסכום כבר קיימת.",
}
COLUMNS = [3.5, 1.3, 1.6, 2, 1.6]
T = TypeVar("T")


def page() -> None:
    st.header("קבלות לבדיקה", anchor=False)
    state = st.session_state
    if notice := state.pop("review_notice", None):
        kind, text = notice
        (st.success if kind == "success" else st.warning)(text)

    store = Store()
    pending = {receipt.id: (receipt, flags) for receipt, flags in store.pending()}
    if not pending:
        if store.approved():
            st.info("אין קבלות שממתינות לבדיקה.")
        else:
            st.info("עדיין אין קבלות. אפשר להוסיף קבלה במסך העלאה והשחרה.")
        return

    if state.get("receipt") not in pending:
        state.pop("receipt", None)
    id = st.selectbox(
        f"קבלות שממתינות: {len(pending)}",
        list(pending),
        format_func=lambda id: _title(pending[id][0]),
        key="receipt",
    )
    receipt, flags = pending[id]
    if state.get("form", {}).get("id") != id:
        state["form"] = {"id": id, "version": 0, "rows": len(receipt.items)}

    st.warning("**למה הקבלה מסומנת:**\n" + "\n".join(f"- {FLAGS[flag]}" for flag in flags))
    form, picture = st.columns([3, 2])
    with picture:
        path = APP_IMAGES_DIR / f"{id}.png"
        if path.exists():
            st.image(str(path), caption="התמונה המושחרת")
        else:
            st.info("התמונה של הקבלה לא נמצאה.")
    with form:
        _edit(store, receipt, flags)


def _title(receipt: Receipt) -> str:
    day = f"{receipt.date:%d/%m/%Y}" if receipt.date else "ללא תאריך"
    return f"{receipt.store or 'חנות לא ידועה'}, {day}"


def _edit(store: Store, receipt: Receipt, flags: list[str]) -> None:
    form = st.session_state["form"]
    prefix = f"{receipt.id}-{form['version']}"
    with st.form(prefix, enter_to_submit=False):
        edited, errors = _fields(receipt, form["rows"], prefix)
        save, approve, add = st.columns(3)
        saving = save.form_submit_button("שמירה ובדיקה מחדש", type="primary")
        approving = approve.form_submit_button("אישור בכל זאת")
        adding = add.form_submit_button("הוספת פריט")

    if adding:
        form["rows"] += 1
        st.rerun()
    if not (saving or approving):
        return
    if errors:
        for error in errors:
            st.error(error)
        return
    if approving and edited == receipt:
        store.approve(receipt.id)
        _finish("success", "הקבלה אושרה ונכנסה לתובנות.")

    # Changes are always checked, so only problems that were shown can be approved.
    new_flags = check(edited, store.all(), date.today())
    store.save(edited, new_flags)
    if new_flags:
        _finish(
            "warning",
            "השינויים נשמרו, אבל עדיין יש סימונים. אפשר לתקן, או לאשר בכל זאת.",
        )
    _finish("success", "הקבלה נשמרה, לא נמצאו בה בעיות, והיא נכנסה לתובנות.")


def _finish(kind: str, text: str) -> None:
    """Reload the screen from the saved receipt."""
    state = st.session_state
    state["review_notice"] = (kind, text)
    version = state["form"]["version"] + 1
    saved = {receipt.id: receipt for receipt in Store().all()}[state["form"]["id"]]
    state["form"] = {"id": saved.id, "version": version, "rows": len(saved.items)}
    st.rerun()


def _fields(receipt: Receipt, rows: int, prefix: str) -> tuple[Receipt | None, list[str]]:
    """Draw the form and return the edited receipt, or the errors to show."""
    errors: list[str] = []
    store_column, date_column = st.columns(2)
    store = store_column.text_input("חנות", receipt.store or "", key=f"{prefix}-store")
    day = date_column.date_input(
        "תאריך",
        receipt.date,
        min_value=min(date(2000, 1, 1), receipt.date or date.max),
        max_value=max(date(2100, 1, 1), receipt.date or date.min),
        format="DD/MM/YYYY",
        key=f"{prefix}-date",
    )

    items = []
    for n in range(rows):
        item = receipt.items[n] if n < len(receipt.items) else None
        edited = _item_row(item, n, f"{prefix}-{n}", errors)
        if edited is not None:
            items.append(edited)

    discount_column, total_column = st.columns(2)
    discount_text = discount_column.text_input(
        "הנחה (₪)", show_money(receipt.discount_agorot), key=f"{prefix}-discount"
    )
    total_text = total_column.text_input(
        "סכום כולל (₪)", show_money(receipt.total_agorot), key=f"{prefix}-total"
    )
    discount = _read(parse_money, discount_text, "ההנחה", errors)
    total = _read(parse_money, total_text, "הסכום הכולל", errors)
    if errors:
        return None, errors
    edited_receipt = Receipt(
        id=receipt.id,
        store=store.strip() or None,
        date=day,
        items=items,
        discount_agorot=discount or 0,
        total_agorot=total,
    )
    return edited_receipt, []


def _item_row(item: Item | None, n: int, key: str, errors: list[str]) -> Item | None:
    """Draw one item. Return None for a deleted or empty row, or when there is an error."""
    columns = st.columns(COLUMNS, vertical_alignment="bottom")
    labels = "visible" if n == 0 else "collapsed"
    name = columns[0].text_input(
        "שם הפריט", item.name if item else "", key=f"{key}-name", label_visibility=labels
    ).strip()
    qty_text = columns[1].text_input(
        "כמות", show_quantity(item.qty if item else None), key=f"{key}-qty", label_visibility=labels
    )
    price_text = columns[2].text_input(
        "מחיר (₪)",
        show_money(item.total_agorot if item else None),
        key=f"{key}-price",
        help="המחיר של כל השורה, לפני הנחות" if n == 0 else None,
        label_visibility=labels,
    )
    category = columns[3].selectbox(
        "קטגוריה",
        CATEGORIES,
        index=CATEGORIES.index(item.category if item else "אחר"),
        key=f"{key}-category",
        label_visibility=labels,
    )
    deleted = columns[4].checkbox("מחיקה", key=f"{key}-delete")

    if deleted or not (name or qty_text.strip() or price_text.strip()):
        return None
    if not name:
        errors.append(f"חסר שם לפריט בשורה {n + 1}.")
    qty = _read(parse_quantity, qty_text, f"הכמות בשורה {n + 1}", errors)
    price = _read(parse_money, price_text, f"המחיר בשורה {n + 1}", errors)
    return Item(name=name, qty=qty, total_agorot=price, category=category)


def _read(parse: Callable[[str], T], text: str, field: str, errors: list[str]) -> T | None:
    try:
        return parse(text)
    except ValueError:
        errors.append(f"לא ניתן לקרוא את {field}: {plain(text)}. יש לכתוב מספר כמו 14.20.")
        return None
