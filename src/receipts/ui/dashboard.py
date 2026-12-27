"""Screen 3: a spending summary, a monthly chart and the insights."""
from collections import defaultdict
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from receipts.insights import insights, month_name
from receipts.models import Receipt
from receipts.ui import source
from receipts.ui.navigation import NO_DEMO_RECEIPTS, NO_RECEIPTS
from receipts.ui.review import CATEGORIES
from receipts.ui.values import plain, show_money, show_quantity

MAX_MONTHS = 12
# One fixed color per category, in an order that stays distinct for color-blind readers.
COLORS = dict(
    zip(
        CATEGORIES,
        ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"],
        strict=True,
    )
)


def page() -> None:
    st.header("תובנות", anchor=False)
    store = source.store()
    receipts = store.approved()
    waiting = len(store.pending())
    if waiting == 1:
        st.warning("קבלה אחת ממתינה לבדיקה, והיא לא נכללת בנתונים שבמסך הזה.")
    elif waiting:
        st.warning(f"{waiting} קבלות ממתינות לבדיקה, והן לא נכללות בנתונים שבמסך הזה.")
    if not receipts:
        if not waiting:
            st.info(NO_DEMO_RECEIPTS if source.is_demo() else NO_RECEIPTS)
        return
    _summary(receipts)
    _chart(receipts)
    _insights(receipts)


def _summary(receipts: list[Receipt]) -> None:
    totals = [r.total_agorot for r in receipts if r.total_agorot is not None]
    today = source.today()
    this_month = sum(
        r.total_agorot or 0
        for r in receipts
        if r.date and (r.date.year, r.date.month) == (today.year, today.month)
    )
    spent, month, count = st.columns(3)
    spent.metric("סך ההוצאות", _shekels(sum(totals)))
    month.metric(f"מתחילת {month_name(today)}", _shekels(this_month))
    count.metric("קבלות", str(len(receipts)))
    if len(totals) < len(receipts):
        st.caption(f"קבלות בלי סכום כולל, שלא נכללות בסך ההוצאות: {len(receipts) - len(totals)}.")


def monthly_totals(
    receipts: list[Receipt],
) -> tuple[list[date], dict[tuple[date, str], int]]:
    """Return the last months, with empty ones between them, and their item totals."""
    totals: dict[tuple[date, str], int] = defaultdict(int)
    for r in receipts:
        for item in r.items:
            if r.date is not None and item.total_agorot is not None:
                totals[r.date.replace(day=1), item.category] += item.total_agorot
    if not totals:
        return [], {}
    first = min(month for month, _ in totals)
    months = [max(month for month, _ in totals)]
    while months[0] > first and len(months) < MAX_MONTHS:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    return months, {key: total for key, total in totals.items() if key[0] in months}


def _chart(receipts: list[Receipt]) -> None:
    months, totals = monthly_totals(receipts)
    if not totals:
        return
    st.subheader("הוצאות לפי חודש וקטגוריה", anchor=False)
    used = [c for c in CATEGORIES if any(category == c for _, category in totals)]
    rows = [
        {
            "חודש": month_name(month),
            "קטגוריה": category,
            "סדר": CATEGORIES.index(category),
            "שקלים": agorot / 100,  # only for the height of the bar
            "סכום": _shekels(agorot),
        }
        for (month, category), agorot in totals.items()
    ]
    chart = (
        alt.Chart(pd.DataFrame(rows))
        .mark_bar(size=40, stroke="white", strokeWidth=2)
        .encode(
            x=alt.X(
                "חודש:N",
                scale=alt.Scale(domain=[month_name(month) for month in months]),
                axis=alt.Axis(title=None, labelAngle=0),
            ),
            y=alt.Y("שקלים:Q", axis=alt.Axis(title="₪", titleAngle=0, tickCount=5)),
            color=alt.Color(
                "קטגוריה:N",
                scale=alt.Scale(domain=used, range=[COLORS[c] for c in used]),
                legend=alt.Legend(title=None, orient="top"),
            ),
            order=alt.Order("סדר:Q"),
            tooltip=["חודש:N", "קטגוריה:N", "סכום:N"],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")
    st.caption(
        "הגרף מחושב ממחירי הפריטים לפני הנחות, ולכן הוא יכול להיות שונה מסך ההוצאות. "
        f"קבלה בלי תאריך או בלי פירוט פריטים לא נכללת בו. מוצגים עד {MAX_MONTHS} חודשים."
    )
    with st.expander("הנתונים בטבלה"):
        table = {
            month_name(month): [_shekels(totals.get((month, c), 0)) for c in used]
            for month in months
        }
        st.table(pd.DataFrame.from_dict(table, orient="index", columns=used))


def _insights(receipts: list[Receipt]) -> None:
    st.subheader("תובנות", anchor=False)
    found = insights(receipts, source.today())
    if not found:
        st.info("עדיין אין תובנות. הן יופיעו כשיהיו מספיק קבלות להשוואה.")
        return
    st.write("לחיצה על תובנה מציגה את הקבלות שמהן היא חושבה.")
    state = st.session_state
    by_id = {receipt.id: receipt for receipt in receipts}
    for n, insight in enumerate(found):
        is_open = state.get("insight") == insight.text
        if st.button(plain(insight.text), key=f"insight-{n}", type="primary" if is_open else "secondary"):
            state["insight"] = None if is_open else insight.text
            st.rerun()
        if is_open:
            with st.container(border=True):
                for id in insight.receipt_ids:
                    _show_receipt(by_id[id])


def _show_receipt(receipt: Receipt) -> None:
    details, picture = st.columns([3, 2])
    with details:
        day = f"{receipt.date:%d/%m/%Y}" if receipt.date else "ללא תאריך"
        st.markdown(f"**{plain(receipt.store or 'חנות לא ידועה')}**, {day}")
        total = "לא ידוע" if receipt.total_agorot is None else _shekels(receipt.total_agorot)
        st.markdown(f"סכום כולל: {total}")
        if receipt.items:
            rows = [
                {
                    "פריט": plain(item.name),
                    "כמות": show_quantity(item.qty),
                    "מחיר (₪)": show_money(item.total_agorot),
                    "קטגוריה": item.category,
                }
                for item in receipt.items
            ]
            st.table(pd.DataFrame(rows).set_index("פריט"))
    with picture:
        path = source.image_path(receipt.id)
        if path.exists():
            st.image(str(path), caption="התמונה המושחרת")


def _shekels(agorot: int) -> str:
    return f"{show_money(agorot)} ₪"
