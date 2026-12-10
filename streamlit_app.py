"""Plan Auditor: a review of the budget before it is approved.

Run:  streamlit run streamlit_app.py
"""
import streamlit as st

st.set_page_config(page_title="Plan Auditor", page_icon=":material/fact_check:", layout="wide")

# Cards: every bordered column is drawn as a card with a soft shadow, so it stands off the page.
if st.get_option("theme.base") == "dark":
    CARD, SHADOW = "#162032", "0 1px 2px rgba(0, 0, 0, .4), 0 10px 28px -16px rgba(0, 0, 0, .7)"
else:
    CARD, SHADOW = "#FFFFFF", "0 1px 2px rgba(15, 23, 42, .06), 0 10px 28px -16px rgba(15, 23, 42, .25)"
st.html(f"""<style>
.stPrintBorderedColumn {{
  background: {CARD};
  box-shadow: {SHADOW};
}}
/* Charts inside a card take the card's white, not the page's grey. */
.stPrintBorderedColumn [data-testid="stVegaLiteChart"],
.stPrintBorderedColumn [data-testid="stVegaLiteChart"] > div,
.stPrintBorderedColumn .vega-embed,
.stPrintBorderedColumn .vega-embed canvas,
.stPrintBorderedColumn .vega-embed svg {{
  background: transparent !important;
}}
</style>""")

page = st.navigation(
    [
        st.Page("app_pages/start.py", title="How it works", icon=":material/info:", default=True),
        st.Page("app_pages/review.py", title="Review", icon=":material/fact_check:"),
    ],
    position="top",
)
page.run()
