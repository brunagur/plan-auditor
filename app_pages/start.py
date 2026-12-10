"""Start screen: what the tool does, how it works, and the way in."""
import pandas as pd
import streamlit as st

import report

REVIEW_PAGE = "app_pages/review.py"


@st.cache_data
def example_file(name):
    return (report.DATA / name).read_bytes()


def open_example():
    st.session_state["source"] = "example"
    st.switch_page(REVIEW_PAGE)


example = report.example_review()
st.html(report.start_hero_html(example))

with st.container(horizontal=True, vertical_alignment="center"):
    if st.button("See an example review", type="primary", icon=":material/arrow_forward:",
                 icon_position="right", key="example_top"):
        open_example()
    st.caption(f"An invented company: {example['budget_lines']:,} budget lines and "
               f"{example['history_months']} months of history. Preview build.")

with st.expander("Check your own files", icon=":material/upload_file:"):
    st.markdown("Your files need the same layout as the example files below. "
                "They are checked in memory and are not stored.")
    with st.container(horizontal=True):
        st.download_button("Example budget", example_file("budget_fy2027.xlsx"), "budget_fy2027.xlsx",
                           icon=":material/download:", on_click="ignore", key="get_budget")
        st.download_button("Example history", example_file("history_24m.xlsx"), "history_24m.xlsx",
                           icon=":material/download:", on_click="ignore", key="get_history")
        st.download_button("Example public figures", example_file("public_figures.csv"),
                           "public_figures.csv", icon=":material/download:", on_click="ignore",
                           key="get_public")
    with st.form("upload", border=False):
        budget_col, history_col, public_col = st.columns(3)
        budget_file = budget_col.file_uploader(
            "Budget workbook", type="xlsx", key="budget_file",
            help="An Excel file with three sheets: Budget, Subtotals and Assumptions.")
        history_file = history_col.file_uploader(
            "History workbook", type="xlsx", key="history_file",
            help="An Excel file with forecast and actual by department, account and month.")
        public_file = public_col.file_uploader(
            "Public figures (optional)", type="csv", key="public_file",
            help="A CSV file with the columns assumption and public_value. "
                 "Without it, the assumptions check is skipped.")
        submitted = st.form_submit_button("Check my files", type="primary", key="check_files")
    if submitted:
        if budget_file is None or history_file is None:
            st.error("Add the budget workbook and the history workbook first.")
        else:
            try:
                tables = report.read_upload(budget_file, history_file, public_file)
                review = report.build_review(budget_file.name, *tables, example=False)
            except ValueError as problem:
                st.error(str(problem))
            except Exception:
                st.error("The files were opened, but the checks could not run on them. "
                         "Compare their layout with the example files.")
            else:
                st.session_state["upload_review"] = review
                st.session_state.pop("upload_ai_memo", None)  # a memo of the previous files
                st.session_state["source"] = "upload"
                st.switch_page(REVIEW_PAGE)

st.space("small")
st.subheader("How it works", anchor=False)
st.caption("Four steps. The first and the last are yours.")
STEPS = [
    ("gray", "person", "You", "Step 1", "You upload two Excel files",
     "The budget, and what was really spent in the last 24 months."),
    ("blue", "bolt", "Automatic", "Step 2", "The computer checks every line, three ways",
     "With fixed formulas, like a spreadsheet. Nothing is guessed."),
    ("blue", "bolt", "Automatic", "Step 3", "AI writes the results in plain words",
     "It does no math. Code checks that every number it writes is in the findings, and each "
     "paragraph shows its source."),
    ("gray", "person", "You", "Step 4", "You review and approve",
     "A short list, ranked by money. Nothing goes out without you."),
]
for column, (color, icon, who, step, title, text) in zip(st.columns(4, border=True), STEPS):
    with column:
        st.markdown(f":{color}-badge[:material/{icon}: {who}]")
        st.caption(step)
        st.markdown(f"**{title}**")
        st.markdown(text)

st.caption("The three checks in step 2")
CHECK_NOTES = [
    ("blue", "1 · File errors", "Lines counted twice, totals that don't add up, plus and minus swapped."),
    ("orange", "2 · Past forecasts",
     "Accounts whose actual keeps landing above or below the forecast, after taking out what moved "
     "the whole company."),
    ("green", "3 · Assumptions",
     "The exchange rate, wages, inflation and interest in the plan, next to public figures."),
]
for column, (color, name, text) in zip(st.columns(3, border=True), CHECK_NOTES):
    with column:
        st.markdown(f":{color}-badge[{name}]")
        st.markdown(text)

st.space("small")
st.subheader("Four of six tasks are done for you", anchor=False)
st.caption("The same review, task by task. The memo comes as a draft and the decision stays yours.")
you, auto, draft = ":gray-badge[You]", ":blue-badge[Automatic]", ":green-badge[Draft ready]"
st.markdown(f"""
| Task | By hand | With Plan Auditor |
|---|---|---|
| Re-add totals and look for duplicates | {you} line by line | {auto} every line |
| Compare past forecasts with real spending | {you} one department at a time | {auto} 24 months at once |
| Look up the exchange rate, inflation, wages and interest | {you} on public websites | {auto} from a public figures file |
| Work out what each gap costs | {you} in a side spreadsheet | {auto} in dollars |
| Write the review memo | {you} from a blank page | {draft} you edit it |
| Decide and approve | {you} | {you} |
| **Time for one review** | About 2 days (analyst's estimate for a plan this size) | Under a second for the checks, then the time to read one page |
""")

st.caption(
    "The two days are a working estimate, not a measurement. Published research points the same way: FP&A teams "
    "spend 46% of their time collecting and validating data "
    "([FP&A Trends Survey 2025](https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2025-OneStream.pdf)), "
    "and the average budget cycle still takes nearly nine weeks "
    "([AFP FP&A Benchmarking Survey 2026](https://www.financialprofessionals.org/training-resources/resources/articles/Details/your-forecast-does-not-have-a-score-it-should)).")

st.space("small")
st.subheader("Why fewer errors get through", anchor=False)
st.caption("A person reviewing a spreadsheet finds 50% to 80% of the errors planted in it, in controlled studies "
           "([Panko, What We Know About Spreadsheet Errors](http://panko.shidler.hawaii.edu/SSR/Mypapers/whatknow.htm)). "
           "The tool found 93% in its test, and you never have to take its word for a number.")
REASONS = [
    ("checklist", "Every line, every time",
     "Under a deadline, a person checks the big lines. The tool checks all of them, the same way each time."),
    ("calculate", "No number is guessed",
     "Every figure comes from a formula. The text is written after the math is done and never changes a number."),
    ("link", "Every sentence shows its source",
     "Each claim points to the row or the public figure behind it, so you can check it in seconds."),
]
for column, (icon, title, text) in zip(st.columns(3, border=True), REASONS):
    with column:
        st.markdown(f":material/{icon}: **{title}**")
        st.markdown(text)

result = report.proof()
if result:
    st.space("small")
    st.subheader(f"Tested on {result['files']} files it had never seen", anchor=False)
    st.caption("Each file is an invented company plan with 20 problems planted in places and sizes drawn at random.")
    caught_col, share_col, alarm_col = st.columns(3)
    caught_col.metric("Planted problems caught", f"{result['caught']:,} of {result['planted']:,}", border=True)
    share_col.metric("Share caught", f"{result['caught'] / result['planted']:.1%}", border=True)
    alarm_col.metric("False alarms", f"{result['false_alarms']} in {result['files']} files", border=True)
    with st.expander("How this was measured, and where it is weaker"):
        st.markdown(
            f"Each test file has 13 file errors, 5 accounts whose actual runs 5% to 15% away from forecast, "
            f"and 2 assumptions set away from the public figure. The history has a typical monthly forecast "
            f"miss of {result['typical_miss']:.0%} and a stretch of months when the whole company runs above "
            f"or below forecast. The rules were fixed before these files were generated.")
        by_check = pd.DataFrame(
            [(check, row["caught"], row["false_alarms"]) for check, row in result["by_check"].items()],
            columns=["Check", "Planted problems caught", "False alarms"])
        st.table(by_check, hide_index=True, alt="Results of the test, by check")
        by_miss = result["past_forecasts_by_typical_miss"]
        st.markdown(
            "**Where it is weaker**\n\n"
            "- This is a simulation, not a test on a real company's books.\n"
            "- The assumptions check is a direct comparison of two numbers, so its perfect score says little.\n"
            "- The past forecasts check weakens as forecasts get noisier. Caught at a typical miss of "
            + ", ".join(f"{level}: {value}" for level, value in by_miss.items()) + ".\n"
            "- It rarely catches a steady gap in accounts that are hard to forecast, such as events or repairs.\n"
            "- The false alarms are almost all one kind: a month several times larger than usual in an "
            "irregular account. It was not a planted error, but it is worth a look.")

st.space("small")
with st.container(border=True, horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
    st.markdown("**See what a finished review looks like**  \n"
                f"The invented company, {example['budget_lines']:,} budget lines, "
                f"{example['history_months']} months of history.")
    if st.button("See an example review", type="primary", icon=":material/arrow_forward:",
                 icon_position="right", key="example_bottom"):
        open_example()
