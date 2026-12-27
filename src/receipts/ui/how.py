"""Demo only: one prepared receipt, from the photo to the self-check."""
import pandas as pd
import streamlit as st

from receipts.checks import TOLERANCE_AGOROT, check
from receipts.ui import source
from receipts.ui.navigation import edit_receipt
from receipts.ui.review import FLAGS
from receipts.ui.values import plain, show_money, show_quantity


def page() -> None:
    st.header("איך זה עובד", anchor=False)
    st.write(
        "המערכת קוראת צילומי קבלות בעברית, בודקת את עצמה, ומחשבת תובנות על ההוצאות. "
        "כך קבלה אחת עוברת את כל השלבים:"
    )
    st.caption(
        "הקבלה בדויה, והתוצאות הוכנו מראש: בהדגמה לא נשלחת תמונה לשום שירות. "
        "טעות הקריאה הוכנסה בכוונה, כדי להראות איך הבדיקה תופסת אותה."
    )
    receipt = next(r for r in source.demo_receipts() if r.id == source.DEMO_EXAMPLE)

    before, after = st.columns(2)
    with before:
        st.subheader("1. הצילום", anchor=False)
        st.write("הצילום נשאר במחשב של המשתמש.")
        st.image(str(source.DEMO_DIR / "before.jpg"), caption="לפני ההשחרה")
    with after:
        st.subheader("2. חיתוך והשחרה", anchor=False)
        st.write("המשתמש מסמן את הפרטים האישיים. רק התמונה הזאת נשלחת לקריאה.")
        st.image(str(source.image_path(receipt.id)), caption="אחרי ההשחרה")

    st.subheader("3. הנתונים שחולצו", anchor=False)
    st.write("מודל ראייה-שפה מחזיר נתונים מסודרים. ערך שלא נקרא נשאר ריק ולא מנוחש.")
    st.markdown(f"**{plain(receipt.store)}**, {receipt.date:%d/%m/%Y}")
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

    st.subheader("4. הבדיקה העצמית", anchor=False)
    expected = sum(item.total_agorot for item in receipt.items) - receipt.discount_agorot
    gap = abs(expected - receipt.total_agorot)
    st.markdown(
        f"- סכום הפריטים פחות ההנחה: {show_money(expected)} ₪\n"
        f"- הסכום הכולל בקבלה: {show_money(receipt.total_agorot)} ₪\n"
        f"- הפער: {show_money(gap)} ₪, והמותר הוא עד {show_money(TOLERANCE_AGOROT)} ₪"
    )
    for flag in check(receipt, [], source.today()):
        st.warning(f"הקבלה מסומנת לבדיקה, ולא נכנסת לתובנות עד שמתקנים או מאשרים. {FLAGS[flag]}")
    st.write("אפשר להשוות לתמונה, למצוא את המחיר השגוי ולתקן אותו:")
    st.button("לתיקון הקבלה", type="primary", on_click=edit_receipt, args=(receipt.id,))
