"""Plan Auditor: a review of the budget before it is approved.

Run:  streamlit run streamlit_app.py
"""
import streamlit as st

st.set_page_config(page_title="Plan Auditor", page_icon=":material/fact_check:", layout="wide")

page = st.navigation(
    [
        st.Page("app_pages/start.py", title="How it works", icon=":material/info:", default=True),
        st.Page("app_pages/review.py", title="Review", icon=":material/fact_check:"),
    ],
    position="top",
)
page.run()
