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
CAPTION = "#B4BDCB" if st.get_option("theme.base") == "dark" else "#5B6472"
st.html(f"""<style>
.stPrintBorderedColumn {{
  background: {CARD};
  box-shadow: {SHADOW};
}}
/* Phones: no block may force the page wider than the screen (flex items default to min-width auto). */
[data-testid="stVerticalBlock"], [data-testid="stHorizontalBlock"], [data-testid="stElementContainer"],
[data-testid="stLayoutWrapper"] {{ min-width: 0; }}
[data-testid="stMarkdownContainer"] table {{ display: block; overflow-x: auto; max-width: 100%; }}
[data-testid="stMetricValue"] {{ font-size: clamp(1.3rem, 6.5vw, 2.25rem); }}
/* Small text stays readable on the dark theme: a touch larger and lighter than the default. */
[data-testid="stCaptionContainer"] p, [data-testid="stCaptionContainer"] li {{
  font-size: 0.9rem;
  color: {CAPTION};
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
