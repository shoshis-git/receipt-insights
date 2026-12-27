"""Screen 2: correct, approve or delete receipts, starting with those that wait."""
from collections import Counter
from collections.abc import Callable, Container
from datetime import date
from typing import TypeVar, get_args

import streamlit as st

from receipts.checks import MAX_AGE_DAYS, check
from receipts.models import Item, Receipt
from receipts.storage import Store
from receipts.ui import source
from receipts.ui.navigation import ALL, NO_DEMO_RECEIPTS, NO_RECEIPTS, REVIEW_PAGE, WAITING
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
    st.header(REVIEW_PAGE, anchor=False)
    state = st.session_state
    if notice := state.pop("review_notice", None):
        kind, text = notice
        (st.success if kind == "success" else st.warning)(text)

    store = source.store()
    pending = dict((receipt.id, flags) for receipt, flags in store.pending())
    receipts = {receipt.id: receipt for receipt in store.all()}
    if not receipts:
        st.info(NO_DEMO_RECEIPTS if source.is_demo() else NO_RECEIPTS)
        return
    show = st.radio(
        "אילו קבלות להציג", [WAITING, ALL], horizontal=True, key="receipts_shown"
    )
    if show == WAITING:
        receipts = {id: receipt for id, receipt in receipts.items() if id in pending}
        if not receipts:
            st.info("אין קבלות שממתינות לבדיקה.")
            return

    titles = _titles(receipts, pending)
    # Set on every run, or the browser keeps showing the name of a deleted or renamed receipt.
    chosen = state.get("receipt")
    state["receipt"] = chosen if chosen in receipts else next(iter(titles))
    id = st.selectbox(
        f"{'קבלות שממתינות' if show == WAITING else 'כל הקבלות'}: {len(receipts)}",
        list(titles),
        format_func=titles.get,
        key="receipt",
    )
    receipt = receipts[id]
    if state.get("deleting") != id:
        state.pop("deleting", None)
    if state.get("form", {}).get("id") != id:
        state["form"] = {"id": id, "version": 0, "rows": len(receipt.items)}

    if id in pending:
        reasons = "\n".join(f"- {FLAGS[flag]}" for flag in pending[id])
        st.warning(f"**למה הקבלה מסומנת:**\n{reasons}")
    else:
        st.info(
            "הקבלה מאושרת ונכללת בתובנות. בשמירה היא תיבדק שוב, "
            "ואם יימצאו בה בעיות היא תעבור להמתנה."
        )
    form, picture = st.columns([3, 2])
    with picture:
        path = source.image_path(id)
        if path.exists():
            st.image(str(path), caption="התמונה המושחרת")
        else:
            st.info("התמונה של הקבלה לא נמצאה.")
    with form:
        _edit(store, receipt, waiting=id in pending)
        _delete(store, id)


def _titles(receipts: dict[str, Receipt], pending: Container[str]) -> dict[str, str]:
    """Name each receipt, newest first. Equal names are numbered, to tell them apart."""
    titles: dict[str, str] = {}
    seen: Counter[str] = Counter()
    for receipt in sorted(receipts.values(), key=lambda r: r.date or date.max, reverse=True):
        day = f"{receipt.date:%d/%m/%Y}" if receipt.date else "ללא תאריך"
        title = f"{receipt.store or 'חנות לא ידועה'}, {day}"
        if receipt.total_agorot is not None:
            title += f", {show_money(receipt.total_agorot)} ₪"
        if receipt.id in pending:
            title += ", ממתינה"
        seen[title] += 1
        titles[receipt.id] = title if seen[title] == 1 else f"{title} ({seen[title]})"
    return titles


def _delete(store: Store, id: str) -> None:
    """Delete the receipt and its redacted image, after a separate confirmation."""
    state = st.session_state
    if state.get("deleting") != id:
        if st.button("מחיקת הקבלה", key=f"delete-{id}"):
            state["deleting"] = id
            st.rerun()
        return
    if source.is_demo():
        st.warning("למחוק את הקבלה? רענון הדף יחזיר אותה.")
    else:
        st.warning("למחוק את הקבלה ואת התמונה המושחרת שלה? לא ניתן לשחזר אותן.")
    yes, no, _ = st.columns([1, 1, 2])
    if no.button("ביטול", key=f"delete-no-{id}"):
        del state["deleting"]
        st.rerun()
    if yes.button("כן, למחוק", key=f"delete-yes-{id}", type="primary"):
        try:
            # The image goes first, so a failure cannot leave it behind without a record.
            source.delete_image(id)
        except OSError:
            st.error("הקבלה לא נמחקה, כי לא ניתן למחוק את התמונה שלה. אפשר לנסות שוב.")
            return
        store.delete(id)
        del state["deleting"]
        deleted = "הקבלה נמחקה." if source.is_demo() else "הקבלה והתמונה המושחרת שלה נמחקו."
        state["review_notice"] = ("success", deleted)
        st.rerun()


def _edit(store: Store, receipt: Receipt, waiting: bool) -> None:
    form = st.session_state["form"]
    prefix = f"{receipt.id}-{form['version']}"
    with st.form(prefix, enter_to_submit=False):
        edited, errors = _fields(receipt, form["rows"], prefix)
        save, add, approve = st.columns(3)
        saving = save.form_submit_button("שמירה ובדיקה מחדש", type="primary")
        adding = add.form_submit_button("הוספת פריט")
        approving = waiting and approve.form_submit_button("אישור בכל זאת")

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
    new_flags = check(edited, store.all(), source.today())
    store.save(edited, new_flags)
    if new_flags:
        found = (
            "עדיין יש סימונים"
            if waiting
            else "נמצאו בעיות, ולכן הקבלה עברה להמתנה ולא נכללת בתובנות"
        )
        _finish("warning", f"השינויים נשמרו, אבל {found}. אפשר לתקן, או לאשר בכל זאת.")
    entered = "נכנסה לתובנות" if waiting else "נשארה בתובנות"
    _finish("success", f"הקבלה נשמרה, לא נמצאו בה בעיות, והיא {entered}.")


def _finish(kind: str, text: str) -> None:
    """Reload the screen from the saved receipt."""
    state = st.session_state
    state["review_notice"] = (kind, text)
    version = state["form"]["version"] + 1
    saved = {receipt.id: receipt for receipt in source.store().all()}[state["form"]["id"]]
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
