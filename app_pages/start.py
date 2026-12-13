"""Start screen: what the tool does, how it works, and the way in."""
import pandas as pd
import streamlit as st

import reader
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
               f"{example['history_months']} months of history.")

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


with st.expander("Check your own files", icon=":material/upload_file:"):
    st.markdown("Any layout works: Excel or CSV, one row per month or one column per month, your own column "
                "names in English or Hebrew. The budget is the only part that is needed; history, subtotals, assumptions and "
                "public figures each switch on a check. For the history, 24 months is the minimum and 36 is "
                "better: in the test, 36 months caught 86% of the biased accounts against 76% with 24. "
                "Files are read in memory and never stored.")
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

st.space("small")
st.subheader("How it works", anchor=False)
st.caption("Four steps. The first and the last are yours.")
STEPS = [
    ("gray", "person", "You", "Step 1", "Upload your files",
     "The budget, in any layout. History optional."),
    ("blue", "bolt", "Automatic", "Step 2", "Every line checked, three ways",
     "Fixed formulas. Nothing is guessed."),
    ("blue", "bolt", "Automatic", "Step 3", "AI writes the memo",
     "No math. Code checks every number it writes."),
    ("gray", "person", "You", "Step 4", "You review and approve",
     "A short list, ranked by money."),
]
for column, (color, icon, who, step, title, text) in zip(st.columns(4, border=True), STEPS):
    with column:
        st.markdown(f":{color}-badge[:material/{icon}: {who}]")
        st.caption(step)
        st.markdown(f"**{title}**")
        st.markdown(text)

st.caption("The three checks in step 2")
CHECK_NOTES = [
    ("blue", "1 · File errors", "Duplicates, totals that don't add up, swapped signs, odd amounts."),
    ("orange", "2 · Past forecasts", "Accounts that keep missing their forecast the same way."),
    ("violet", "3 · Assumptions", "Exchange rate, wages, inflation and interest, next to public figures."),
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
| Compare past forecasts with real spending | {you} one department at a time | {auto} {example['history_months']} months at once |
| Look up the exchange rate, inflation, wages and interest | {you} on public websites | {auto} from a public figures file |
| Work out what each gap costs | {you} in a side spreadsheet | {auto} in dollars |
| Write the review memo | {you} from a blank page | {draft} you edit it |
| Decide and approve | {you} | {you} |
| **Time for one review** | About 2 days (analyst's estimate for a plan this size) | Under a second for the checks, then the time to read one page |
""")

with st.expander("Where the two days and the research come from", icon=":material/menu_book:"):
    st.markdown(
        "- The two days are an analyst's working estimate for a plan this size, not a measurement.\n"
        "- FP&A teams spend 46% of their time collecting and validating data "
        "([FP&A Trends Survey 2025](https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2025-OneStream.pdf)).\n"
        "- The average budget cycle takes nearly nine weeks "
        "([AFP FP&A Benchmarking Survey 2026](https://www.financialprofessionals.org/training-resources/resources/articles/Details/your-forecast-does-not-have-a-score-it-should)).\n"
        "- A person reviewing a spreadsheet finds 50% to 80% of the errors planted in it "
        "([Panko, What We Know About Spreadsheet Errors](http://panko.shidler.hawaii.edu/SSR/Mypapers/whatknow.htm)). "
        "The tool found 93% in its test.")

st.space("small")
st.subheader("Why fewer errors get through", anchor=False)
REASONS = [
    ("checklist", "Every line, every time", "Not only the big ones, and never tired."),
    ("calculate", "No number is guessed", "Every figure comes from a formula."),
    ("link", "Every sentence shows its source", "The row or the public figure behind it."),
]
for column, (icon, title, text) in zip(st.columns(3, border=True), REASONS):
    with column:
        st.markdown(f":material/{icon}: **{title}**")
        st.caption(text)

result = report.proof()
if result:
    st.space("small")
    st.subheader(f"Tested on {result['files']} files it had never seen", anchor=False)
    st.caption("Each file is an invented company plan with 20 problems planted in places and sizes drawn at random.")
    caught_col, share_col, alarm_col = st.columns(3, border=True)
    caught_col.metric("Planted problems caught", f"{result['caught']:,} of {result['planted']:,}")
    share_col.metric("Share caught", f"{result['caught'] / result['planted']:.1%}")
    alarm_col.metric("False alarms", f"{result['false_alarms']} in {result['files']} files")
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

st.space("small")
(cta,) = st.columns(1, border=True)
with cta.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
    st.markdown("**See what a finished review looks like**  \n"
                f"The invented company, {example['budget_lines']:,} budget lines, "
                f"{example['history_months']} months of history.")
    if st.button("See an example review", type="primary", icon=":material/arrow_forward:",
                 icon_position="right", key="example_bottom"):
        open_example()
