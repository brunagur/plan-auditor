"""Start screen: what the tool does, how it works, and the way in."""
import pandas as pd
import streamlit as st

import reader
import report
from report import money

REVIEW_PAGE = "app_pages/review.py"


@st.cache_data
def example_file(name):
    return (report.DATA / name).read_bytes()


def open_example():
    st.session_state["source"] = "example"
    st.switch_page(REVIEW_PAGE)


example = report.example_review()
amounts, counts = report.totals(example)
proof = report.proof()
st.html(report.hero_chips(
    "Plan Auditor", "A second pair of eyes on the budget, before you approve it.",
    ["Every line checked three ways", "Ranked by money", "Every number from a formula, AI only writes",
     f"Tested on {proof['files']} plans, {proof['caught'] / proof['planted']:.0%} of planted problems caught" if proof else "Tested on invented plans"]))

# ---- three steps ----
for col, (icon, title, text) in zip(st.columns(3, border=True), [
        (":material/upload_file:", "1 · Your budget file", "Any layout, Excel or CSV. History and public figures optional."),
        (":material/fact_check:", "2 · Three checks run", "File errors, past forecasts, assumptions. Fixed formulas."),
        (":material/checklist:", "3 · One ranked list", "Largest money first, a memo drafted, the decision yours.")]):
    with col:
        st.markdown(f"#### {icon} {title}")
        st.caption(text)

# ---- the example as a dashboard tile ----
st.subheader("See it on an example plan", anchor=False)
left, right = st.columns([2, 3], border=True)
with left:
    st.metric("Needs a second look", money(sum(amounts.values())),
              f"{len(example['findings'])} findings · {example['budget_lines']:,} lines · {example['history_months']} months", delta_color="off", delta_arrow="off")
    st.html(report.split_bar_html(amounts))
    st.html(report.legend_html())
    if st.button("Open the example review", type="primary", icon=":material/arrow_forward:", icon_position="right",
                 key="example_top", width="stretch"):
        open_example()
with right:
    st.markdown("**Where to look first** · the largest findings of the example")
    st.altair_chart(report.chart_findings(example, count=6), width="stretch")

# ---- the three checks as questions ----
for col, check in zip(st.columns(3, border=True), report.CHECKS):
    with col:
        st.markdown(f"<span style='color:{report.COLOR_ON_NAVY[check]};font-weight:600'>{check}</span>", unsafe_allow_html=True)
        st.caption(report.QUESTION[check])

PART_NAMES = {"budget": "Budget", "history": "History: forecast and actual", "subtotals": "Department subtotals",
              "assumptions": "Assumptions", "public": "Public figures"}
ROLE_NAMES = {"department": "Department", "cost_center": "Cost center", "account": "Account",
              "type": "Cost or revenue", "paid_in": "Currency", "month": "Month", "amount": "Amount",
              "forecast": "Forecast", "actual": "Actual", "stated_total": "Stated total",
              "assumption": "Assumption", "plan_value": "Plan value", "unit": "Unit",
              "public_value": "Public value", "source": "Source"}
NOT_HERE = "Not in these files"
NO_COLUMN = "—"


READER_STAMP = reader.code_stamp()  # a new reader must not be served the sheets an older one cached


@st.cache_data(show_spinner=False)
def _read_sheets(name, data, stamp=READER_STAMP):
    """The sheets of one uploaded file, cached on its bytes (and on the reader's code) so a rerun does not
    read it again. The Excel column letters travel beside the tables: the cache pickles them, and a table's
    attrs do not survive pickling in every pandas version."""
    import io
    file = io.BytesIO(data)
    file.name = name
    book = reader.read_workbook(file)
    return book, {sheet: reader.column_letters(table) for sheet, table in book.items()}


def read_sheets(name, data):
    book, letters = _read_sheets(name, data)
    for sheet, table in book.items():
        table.attrs[reader.EXCEL_COLUMNS] = letters.get(sheet, {})
    return book


def plan_from_widgets(sheets, guess, batch):
    """The reading plan, as corrected on screen; falls back to the guess for anything not touched."""
    plan = {}
    for kind in reader.ROLES_BY_SHEET:
        sheet = st.session_state.get(f"{batch}:{kind}:sheet", (guess[kind] or {}).get("sheet", NOT_HERE))
        if sheet == NOT_HERE or sheet not in sheets:
            plan[kind] = None
            continue
        guessed = guess[kind] if guess[kind] and guess[kind]["sheet"] == sheet else \
            {"sheet": sheet, "wide": kind in ("budget", "history") and reader.is_wide(sheets[sheet]),
             "columns": reader.guess_columns(sheets[sheet].columns, reader.ROLES_BY_SHEET[kind])}
        columns = {}
        for role in reader.ROLES_BY_SHEET[kind]:
            column = st.session_state.get(f"{batch}:{kind}:{role}", guessed["columns"].get(role, NO_COLUMN))
            if column != NO_COLUMN and column in sheets[sheet].columns:
                columns[role] = column
        wide = st.session_state.get(f"{batch}:{kind}:wide", guessed["wide"])
        plan[kind] = {"sheet": sheet, "wide": wide, "columns": columns}
    return plan


def total_rows_in_budget(sheets, plan):
    """How many 'Total ...' rows the budget sheet holds: they stand in for a subtotals sheet."""
    p = plan.get("budget")
    if not p or p.get("sheet") not in sheets:
        return 0
    return len(reader.split_total_rows(sheets[p["sheet"]])[1])


def reading_summary(plan, sheets=None):
    rows = []
    for kind, name in PART_NAMES.items():
        p = plan[kind]
        if not p and kind == "subtotals" and sheets is not None and total_rows_in_budget(sheets, plan):
            rows.append((name, plan["budget"]["sheet"], f"{total_rows_in_budget(sheets, plan)} 'Total' rows inside the budget"))
            continue
        if not p:
            rows.append((name, NOT_HERE, "Skipped" if kind != "budget" else "Needed"))
            continue
        layout = " · one column per month" if p["wide"] else ""
        if kind == "budget" and reader.same_sheet(plan):
            layout += " · the forecast column, latest year"
        found = ", ".join(f"{ROLE_NAMES[r]} ← {c}" for r, c in p["columns"].items())
        rows.append((name, p["sheet"] + layout, found or "No column recognised"))
    return pd.DataFrame(rows, columns=["Part", "Sheet", "Columns recognised"])


st.subheader("Try it with your own files", anchor=False)
with st.expander("Upload the budget, and the history and public figures if you have them", icon=":material/upload_file:"):
    st.markdown("**Any layout** · Excel or CSV, English or Hebrew headers. Only the budget is needed; history (36 months is best), "
                "assumptions and public figures each switch on a check. Nothing is stored.")
    with st.container(horizontal=True):
        st.download_button("Example budget", example_file("budget_fy2027.xlsx"), "budget_fy2027.xlsx",
                           icon=":material/download:", on_click="ignore", key="get_budget")
        st.download_button("Example history", example_file("history_36m.xlsx"), "history_36m.xlsx",
                           icon=":material/download:", on_click="ignore", key="get_history")
        st.download_button("Example public figures", example_file("public_figures.csv"),
                           "public_figures.csv", icon=":material/download:", on_click="ignore",
                           key="get_public")
    files = st.file_uploader("Your files", type=["xlsx", "xlsm", "xls", "csv"], accept_multiple_files=True,
                             key="own_files", help="One or several files. Sheets can have any name.")
    if files:
        batch = str(hash(tuple((f.name, f.size) for f in files)))
        sheets, broken = {}, []
        for file in files:
            try:
                book = read_sheets(file.name, file.getvalue())
            except Exception:
                broken.append(file.name)
                continue
            for name, table in book.items():
                sheets[name if name not in sheets else f"{name} ({file.name})"] = table
        for name in broken:
            st.error(f"'{name}' could not be opened as an Excel or CSV file.")
        if sheets:
            guess = reader.plan_reading(sheets)
            plan = plan_from_widgets(sheets, guess, batch)
            st.markdown("**How your files were read**")
            st.table(reading_summary(plan, sheets), hide_index=True, alt="Which sheet and columns were taken for each part")
            if st.toggle("Correct the reading", key=f"{batch}:correct",
                         help="Pick the sheet and the columns yourself if a guess is wrong."):
                sheet_names = [NOT_HERE] + list(sheets)
                for kind in reader.ROLES_BY_SHEET:
                    with st.container(border=True):
                        current = plan[kind]["sheet"] if plan[kind] else NOT_HERE
                        sheet = st.selectbox(PART_NAMES[kind], sheet_names, index=sheet_names.index(current),
                                             key=f"{batch}:{kind}:sheet")
                        if sheet != NOT_HERE:
                            columns = [NO_COLUMN] + list(sheets[sheet].columns)
                            chosen = plan[kind]["columns"] if plan[kind] and plan[kind]["sheet"] == sheet else {}
                            roles = reader.ROLES_BY_SHEET[kind]
                            wide = False
                            if kind in ("budget", "history"):
                                wide = st.checkbox("One column per month", key=f"{batch}:{kind}:wide",
                                                   value=plan[kind]["wide"] if plan[kind] else False)
                            for column, role in zip(st.columns(len(roles)), roles):
                                if wide and role in ("month", "amount", "actual"):
                                    continue
                                value = chosen.get(role, NO_COLUMN)
                                column.selectbox(ROLE_NAMES[role], columns,
                                                 index=columns.index(value) if value in columns else 0,
                                                 key=f"{batch}:{kind}:{role}")
                plan = plan_from_widgets(sheets, guess, batch)
            plan_year = None
            if reader.same_sheet(plan):
                sheet = sheets[plan["budget"]["sheet"]]
                latest = reader.latest_year(sheet, plan["budget"]["columns"].get("month", ""))
                plan_year = st.number_input("Year of the plan (the earlier months are the history)", 2000, 2100,
                                            latest or pd.Timestamp.today().year, key=f"{batch}:year")
            elif any(p and p["wide"] for p in plan.values()):
                plan_year = st.number_input("Year of the plan, for month headers without a year", 2000, 2100,
                                            pd.Timestamp.today().year + 1, key=f"{batch}:year")
            if st.button("Run the checks", type="primary", icon=":material/play_arrow:", key="check_files"):
                try:
                    tables = reader.build_tables(sheets, plan, plan_year)
                    tables = report.fill_public_figures(tables)
                    label = files[0].name if len(files) == 1 else f"{len(files)} files"
                    review = report.build_review(label, *tables[:5], example=False, notes=tables[5])
                except ValueError as problem:
                    st.error(str(problem))
                except Exception:
                    st.error("The files were opened, but the checks could not run on them. "
                             "Use 'Correct the reading' above to point at the right sheet and columns.")
                else:
                    st.session_state["upload_review"] = review
                    st.session_state.pop("upload_ai_memo", None)  # a memo of the previous files
                    st.session_state["source"] = "upload"
                    st.switch_page(REVIEW_PAGE)

if proof:
    st.subheader(f"Tested on {proof['files']} plans it had never seen", anchor=False)
    k = st.columns(3, border=True)
    report.kpi(k[0], "Planted problems caught", f"{proof['caught'] / proof['planted']:.1%}", sub=f"{proof['caught']:,} of {proof['planted']:,}")
    report.kpi(k[1], "False alarms", f"{proof['false_alarms']}", sub=f"in {proof['files']} files")
    report.kpi(k[2], "Real city budget", "78% vs 61%", sub="flagged accounts missed again (Baton Rouge)")

with st.expander("Four of six tasks are done for you", icon=":material/task_alt:"):
    you, auto, draft = ":gray-badge[You]", ":blue-badge[Automatic]", ":green-badge[Draft ready]"
    st.markdown(f"""
| Task | By hand | With Plan Auditor |
|---|---|---|
| Re-add totals and look for duplicates | {you} line by line | {auto} every line |
| Compare past forecasts with real spending | {you} one department at a time | {auto} {example['history_months']} months at once |
| Look up the exchange rate, inflation, wages and interest | {you} on public websites | {auto} from a public figures file |
| Work out what each gap costs | {you} in a side spreadsheet | {auto} in dollars |
| Write the review memo | {you} from a blank page | {draft} you edit it |
| Decide and approve | {you} | {you} |
| **Time for one review** | About 2 days (analyst's estimate for a plan this size) | Under a second for the checks, then the time to read one page |
""")
    st.markdown(
        "- The two days are an analyst's working estimate for a plan this size, not a measurement.\n"
        "- FP&A teams spend 46% of their time collecting and validating data "
        "([FP&A Trends Survey 2025](https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2025-OneStream.pdf)).\n"
        "- The average budget cycle takes nearly nine weeks "
        "([AFP FP&A Benchmarking Survey 2026](https://www.financialprofessionals.org/training-resources/resources/articles/Details/your-forecast-does-not-have-a-score-it-should)).\n"
        "- A person reviewing a spreadsheet finds 50% to 80% of the errors planted in it "
        "([Panko, What We Know About Spreadsheet Errors](http://panko.shidler.hawaii.edu/SSR/Mypapers/whatknow.htm)). "
        "The tool found 93% in its test.")

if proof:
    with st.expander("How this was measured, and where it is weaker", icon=":material/science:"):
        st.markdown(
            f"Each test file has 13 file errors, 5 accounts whose actual runs 5% to 15% away from forecast, "
            f"and 2 assumptions set away from the public figure. The history has a typical monthly forecast "
            f"miss of {proof['typical_miss']:.0%} and a stretch of months when the whole company runs above "
            f"or below forecast. The rules were fixed before these files were generated.")
        by_check = pd.DataFrame(
            [(check, row["caught"], row["false_alarms"]) for check, row in proof["by_check"].items()],
            columns=["Check", "Planted problems caught", "False alarms"])
        st.table(by_check, hide_index=True, alt="Results of the test, by check")
        by_miss = proof["past_forecasts_by_typical_miss"]
        st.markdown(
            "**Where it is weaker**\n\n"
            "- The 100 files are a simulation. On a real city budget (Baton Rouge, public data, 2018 to 2025), "
            "the accounts flagged from 36 months of history missed the same way again the next year "
            "78% of the time, against 61% for the rest. Real books are the harder test.\n"
            "- The assumptions check is a direct comparison of two numbers, so its perfect score says little.\n"
            "- The past forecasts check weakens as forecasts get noisier. Caught at a typical miss of "
            + ", ".join(f"{level}: {value}" for level, value in by_miss.items()) + ".\n"
            "- It rarely catches a steady gap in accounts that are hard to forecast, such as events or repairs.\n"
            "- The false alarms are almost all one kind: a month several times larger than usual in an "
            "irregular account. It was not a planted error, but it is worth a look.\n"
            "- More history helps: with 36 months instead of 24, the past forecasts check caught 86% "
            "instead of 76%, with fewer false alarms (measured on 100 other files).")
