"""The flexible reader: other column names, months as columns, CSV, missing parts, bad files."""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import checks
import reader  # noqa: E402
import report  # noqa: E402


def _xlsx(frames, names=None):
    """An in-memory workbook; frames is a DataFrame or a list of them."""
    frames = frames if isinstance(frames, list) else [frames]
    names = names or [f"Sheet{i + 1}" for i in range(len(frames))]
    file = io.BytesIO()
    with pd.ExcelWriter(file) as writer:
        for frame, name in zip(frames, names):
            frame.to_excel(writer, sheet_name=name, index=False)
    file.seek(0)
    file.name = "test.xlsx"
    return file


def _csv(frame, name="test.csv"):
    file = io.BytesIO(frame.to_csv(index=False).encode())
    file.name = name
    return file


@pytest.fixture(scope="module")
def example_budget():
    budget = pd.read_excel(ROOT / "data" / "budget_fy2027.xlsx")
    budget["amount_usd"] = pd.to_numeric(budget["amount_usd"], errors="coerce")
    return budget


def test_parse_month_accepts_common_spellings():
    for value in ["2027-03", "Mar-27", "March 2027", "2027 March", "2027-Mar", "03/2027", 202703,
                  pd.Timestamp("2027-03-15"), "15/03/2027"]:
        assert reader.parse_month(value) == "2027-03", value
    assert reader.parse_month("Q1") is None
    assert reader.parse_month(None) is None


def test_one_budget_vs_actual_table_gives_plan_and_history():
    """A single 'budget vs actual' export: the latest year's forecast is the plan, earlier months the history."""
    months = pd.period_range("2023-01", "2025-12", freq="M").strftime("%Y-%m")
    rows = [{"Dept": d, "Account": a, "Period": m, "Budget": 1000.0, "Actual": 1000.0 + (i % 7) * 10}
            for d in ("Sales", "Ops") for a in ("Travel", "Rent") for i, m in enumerate(months)]
    sheets = reader.read_workbook(_csv(pd.DataFrame(rows), "bva.csv"))
    plan = reader.plan_reading(sheets)
    assert reader.same_sheet(plan) and plan["budget"]["columns"]["amount"] == "Budget"
    budget, _subtotals, _assumptions, history, _public, notes = reader.build_tables(sheets, plan)
    assert sorted(budget.month.unique()) == list(months[-12:])
    assert len(budget) == 4 * 12
    assert history.month.max() == "2024-12" and history.month.nunique() == 24
    assert any("forecast for 2025" in n for n in notes)
    budget, *_rest = reader.build_tables(sheets, plan, plan_year=2024)
    assert budget.month.str.startswith("2024").all()


def test_example_files_read_the_same_through_the_flexible_reader():
    files = [open(ROOT / "data" / name, "rb") for name in ("budget_fy2027.xlsx", "history_36m.xlsx", "public_figures.csv")]
    tables, plan, _sheets = report.read_upload(files)
    assert {k for k, v in plan.items() if v} == {"budget", "history", "subtotals", "assumptions", "public"}
    budget, subtotals, assumptions, history, public, notes = tables
    assert len(budget) == 1730 and len(history) > 0 and public is not None
    assert notes == []


def test_wide_budget_with_other_names_and_csv_history(example_budget):
    wide = example_budget.pivot_table(index=["department", "account"], columns="month", values="amount_usd",
                                      aggfunc="sum").reset_index()
    wide.columns = ["Dept", "Line item"] + [pd.Timestamp(m + "-01").strftime("%b-%y") for m in wide.columns[2:]]
    history = (pd.read_excel(ROOT / "data" / "history_36m.xlsx")
               .rename(columns={"department": "Division", "account": "GL Account", "month": "Period",
                                "forecast_usd": "Forecast", "actual_usd": "Actuals"}).drop(columns="type"))
    tables, plan, _ = report.read_upload([_xlsx(wide, ["FY27 Plan"]), _csv(history, "history.csv")])
    assert plan["budget"]["wide"] is True
    assert plan["budget"]["columns"] == {"department": "Dept", "account": "Line item"}
    assert plan["history"]["columns"]["actual"] == "Actuals"
    budget, _, _, history_table, _, notes = tables
    assert sorted(budget.month.unique())[0] == "2027-01" and budget.month.nunique() == 12
    assert history_table.month.nunique() == 36
    assert any("No subtotals sheet" in n for n in notes) and any("No assumptions sheet" in n for n in notes)


def test_hebrew_headers_months_and_text_numbers():
    """An Israeli company's export: Hebrew column names, Hebrew month names, amounts typed with ₪ and commas."""
    months = ["ינואר 2027", "פברואר 2027", "מרץ 2027"]
    budget = pd.DataFrame([{"מחלקה": d, "מרכז עלות": "מרכז", "חשבון": a, "סוג": t, "מטבע": "ILS",
                            "חודש": m, "תקציב": 1500.0}
                           for d, a, t in (("מכירות", "נסיעות", "הוצאה"), ("מכירות", "הכנסות ממכירות", "הכנסה"))
                           for m in months])
    history = pd.DataFrame([{"מחלקה": "מכירות", "חשבון": "נסיעות", "חודש": f"{m} 2026", "תחזית": "₪1,200",
                             "בפועל": "(1,300)" if i == 0 else "1,250"}
                            for i, m in enumerate(["ינואר", "פברואר", "מרץ"])])
    tables, plan, _ = report.read_upload([_xlsx([budget, history], ["תקציב 2027", "תחזית מול ביצוע"])])
    assert plan["budget"]["columns"]["amount"] == "תקציב" and plan["budget"]["columns"]["paid_in"] == "מטבע"
    assert plan["history"]["columns"] == {"department": "מחלקה", "account": "חשבון", "month": "חודש",
                                          "forecast": "תחזית", "actual": "בפועל"}
    b, _s, _a, h, _p, _notes = tables
    assert sorted(b.month.unique()) == ["2027-01", "2027-02", "2027-03"]
    assert set(b[b.account == "נסיעות"].type) == {"Cost"} and set(b[b.account != "נסיעות"].type) == {"Revenue"}
    assert (b.paid_in == "ILS").all()
    assert list(h.sort_values("month").actual_usd) == [-1300.0, 1250.0, 1250.0] and (h.forecast_usd == 1200.0).all()
    assert reader.parse_month("אוגוסט 27") == "2027-08" and reader.parse_month("2027 דצמבר") == "2027-12"


def test_annual_budget_and_forecast_are_spread_over_the_months():
    """A file that posts the budget once a year (one month holds it, the others are 0) is read as monthly."""
    months = pd.period_range("2023-01", "2025-12", freq="M").strftime("%Y-%m")
    rows = []
    for d in ("Sales", "Ops"):
        for a in ("Travel", "Rent", "Phones", "Repairs", "Fees", "Power"):
            for i, m in enumerate(months):
                season = 1.5 if m.endswith("-03") else 1.0
                rows.append({"Dept": d, "Account": a, "Period": m,
                             "Budget": 12000.0 if m.endswith("-01") else 0.0, "Actual": 1000.0 * season})
    sheets = reader.read_workbook(_csv(pd.DataFrame(rows), "annual.csv"))
    plan = reader.plan_reading(sheets)
    budget, _s, _a, history, _p, notes = reader.build_tables(sheets, plan)
    assert any("once a year" in n for n in notes)
    assert budget.month.nunique() == 12 and (pd.to_numeric(budget.amount_usd) == 1000.0).all()
    assert history.month.nunique() == 24 and (history.forecast_usd > 0).all()
    march = history[history.month.str.endswith("-03")].forecast_usd
    other = history[~history.month.str.endswith("-03")].forecast_usd
    assert march.mean() > other.mean()  # the spread follows each account's own pattern
    assert abs(history.groupby(["department", "account"]).forecast_usd.sum().iloc[0] - 24000.0) < 1e-6


def test_bare_month_names_take_the_plan_year(example_budget):
    wide = example_budget.pivot_table(index=["department", "account"], columns="month", values="amount_usd",
                                      aggfunc="sum").reset_index()
    wide.columns = ["department", "account"] + [pd.Timestamp(m + "-01").strftime("%b") for m in wide.columns[2:]]
    tables, _, _ = report.read_upload([_xlsx(wide)], plan_year=2031)
    assert set(tables[0].month.str[:4]) == {"2031"}


def test_budget_only_skips_the_other_checks(example_budget):
    budget = example_budget.rename(columns={"amount_usd": "Amount", "month": "Month"}).drop(columns=["type", "paid_in"])
    tables, _, _ = report.read_upload([_xlsx(budget)])
    review = report.build_review("test", *tables[:5], example=False, notes=tables[5])
    assert review["history_months"] == 0 and review["accounts"].empty
    assert review["assumptions_checked"] is False
    assert any("past forecasts check was skipped" in n for n in review["notes"])
    assert (review["findings"].check == "File errors").all()


def test_unreadable_and_unrecognised_files_fail_with_plain_messages():
    with pytest.raises(ValueError, match="could not be opened"):
        report.read_upload([io.BytesIO(b"hello")])
    with pytest.raises(ValueError, match="No sheet looks like a budget"):
        report.read_upload([_xlsx(pd.DataFrame({"a": [1, 2], "b": [3, 4]}))])


def test_messy_sheet_title_rows_total_rows_notes_and_blank_columns():
    """Title lines above the header, 'Total' rows among the lines, a one-cell note, a blank column."""
    months = ["Jan 2027", "Feb 2027", "Mar 2027"]
    rows = [["Acme - FY2027 budget - draft", None, None, None, None, None],
            [None] * 6,
            ["Unit", "Team", "Account name", None, *months],
            ["Sales", "EMEA", "Travel", None, 100, 110, 120],
            ["Sales", "EMEA", "Rent", None, 300, 300, 300],
            ["Total Sales", None, None, None, 400, 410, 425],  # March overstated by 5
            ["Note: still under discussion", None, None, None, None, None, None],
            ["Ops", "Plant", "Power", None, 50, 60, 70],
            ["Total Ops", None, None, None, 50, 60, 70]]
    raw = pd.DataFrame(rows)
    file = io.BytesIO()
    with pd.ExcelWriter(file) as writer:
        raw.to_excel(writer, sheet_name="Plan", index=False, header=False)
    file.seek(0)
    file.name = "messy.xlsx"
    sheets = reader.read_workbook(file)
    table = sheets["Plan"]
    assert list(table.columns[:3]) == ["Unit", "Team", "Account name"] and "Jan 2027" in table.columns
    plan = reader.plan_reading(sheets)
    assert plan["budget"]["columns"]["department"] == "Unit" and plan["budget"]["columns"]["cost_center"] == "Team"
    budget, subtotals, _a, _h, _p, notes = reader.build_tables(sheets, plan, 2027)
    assert len(budget) == 9 and not budget.account.str.startswith("Total").any()
    assert len(subtotals) == 6 and set(subtotals.department) == {"Sales", "Ops"}
    assert float(subtotals[(subtotals.department == "Sales") & (subtotals.month == "2027-03")].stated_total_costs_usd.iloc[0]) == 425
    assert any("'Total' rows inside the budget" in n for n in notes)
    # The rows a person sees in Excel: 'Travel' is on row 4, 'Total Sales' on row 6, 'Power' on row 8.
    assert set(budget[budget.account == "Travel"].row) == {4} and set(budget[budget.account == "Power"].row) == {8}
    assert set(subtotals[subtotals.department == "Sales"].row) == {6} and set(subtotals.sheet) == {"Budget sheet"}
    # Excel cells: the blank column D was dropped, yet March is still column G.
    assert set(budget[budget.account == "Travel"].cell) == {"E4", "F4", "G4"}
    found = checks.check_file(*checks.prepare(budget, subtotals))
    assert [f for f in found if f["kind"] == "subtotal"][0]["where"] == "Budget sheet, cell G6"


def _wide_rows():
    rows = []
    for d, cc, acc in (("Sales", "EMEA", "Travel"), ("Sales", "EMEA", "Rent"), ("Ops", "Plant", "Power")):
        rows.append([d, cc, acc, *[1000 + 10 * m for m in range(12)]])
    return rows


def _excel(sheets):
    """{sheet: rows} -> an in-memory .xlsx read as an upload."""
    file = io.BytesIO()
    with pd.ExcelWriter(file) as writer:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False, header=False)
    file.seek(0)
    file.name = "book.xlsx"
    return file


def test_real_dates_in_the_header_are_months():
    import datetime as dt
    header = ["Department", "Cost center", "Account", *[dt.datetime(2027, m, 1) for m in range(1, 13)]]
    sheets = reader.read_workbook(_excel({"Budget": [header, *_wide_rows()]}))
    plan = reader.plan_reading(sheets)
    assert plan["budget"]["wide"]
    budget = reader.build_tables(sheets, plan, 2027)[0]
    assert len(budget) == 36 and budget.month.min() == "2027-01" and budget.month.max() == "2027-12"
    assert set(budget[budget.month == "2027-01"].cell) == {"D2", "D3", "D4"}


def test_months_down_the_rows_and_one_column_per_account():
    rows = [["Month", "Sales - Travel", "Sales - Rent", "Ops / Power"]]
    rows += [[f"2027-{m:02d}", 100 + m, 300, 50] for m in range(1, 13)]
    sheets = reader.read_workbook(_excel({"Plan": rows}))
    plan = reader.plan_reading(sheets)
    assert plan["budget"]["transposed"]
    budget = reader.build_tables(sheets, plan, 2027)[0]
    assert len(budget) == 36 and set(budget.department) == {"Sales", "Ops"} and set(budget.account) == {"Travel", "Rent", "Power"}
    travel_march = budget[(budget.account == "Travel") & (budget.month == "2027-03")].iloc[0]
    assert travel_march.amount_usd == 103 and travel_march.cell == "B4"  # header on row 1, March on row 4


def test_csv_with_semicolons_decimal_commas_and_windows_hebrew_encoding():
    lines = ["מחלקה;מרכז עלות;חשבון;חודש;סכום"]
    for m in range(1, 13):
        lines.append(f"Sales;EMEA;Travel;{m:02d}/2027;1.234,50")
        lines.append(f"Ops;Plant;Power;{m:02d}/2027;(200)")
    file = io.BytesIO("\n".join(lines).encode("cp1255"))
    file.name = "plan.csv"
    sheets = reader.read_workbook(file)
    plan = reader.plan_reading(sheets)
    budget = reader.build_tables(sheets, plan, 2027)[0]
    assert len(budget) == 24 and budget.month.min() == "2027-01"
    assert pd.api.types.is_numeric_dtype(budget.amount_usd)  # a CSV's numbers are numbers, not text findings
    assert float(budget[budget.account == "Travel"].amount_usd.iloc[0]) == 1234.5
    assert float(budget[budget.account == "Power"].amount_usd.iloc[0]) == -200


def test_text_numbers_in_many_notations():
    values = ["1,200", "1.234,56", "12,5", "₪ 9,800", "(1,200)", "1,234.56", "2,0%", "5.5%", "1 200", "abc"]
    got = reader._number(pd.Series(values)).tolist()
    assert got[:9] == [1200.0, 1234.56, 12.5, 9800.0, -1200.0, 1234.56, 2.0, 5.5, 1200.0] and pd.isna(got[9])
