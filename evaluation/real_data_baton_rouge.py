"""Plan Auditor on a real public budget: the City of Baton Rouge / Parish of East Baton Rouge.

The city publishes every expense account month by month, with the budget and what was really spent,
from 2018 on (public domain, data.brla.gov, dataset 5emz-4788). That lets the past forecasts check
be tested out of sample on real figures:

  1. The check sees the history up to 2024 and flags the accounts whose spending kept landing on the
     same side of the budget.
  2. 2025 is kept hidden. Did the flagged accounts miss the same way again in 2025?

The city posts one annual budget per account, so a monthly forecast has to be made from it. Two ways
are measured: spread evenly over 12 months, and spread by the account's own seasonal pattern in the
other years of the history (a month's actual never shapes its own forecast). The seasonal spread was
chosen with 2024 as the hidden year and then confirmed on 2025, so the 2025 figures were not tuned.
The accounts are department x expense character (personal services, benefits, supplies, contractual
services): the level a finance team would review.

Run:  python evaluation/real_data_baton_rouge.py path/to/City-Parish_Expense_Budget.csv
Writes evaluation/real_data_baton_rouge.json.
"""
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checks  # noqa: E402
import report  # noqa: E402

CHARACTERS = ["PERSONAL SERVICES", "EMPLOYEE BENEFITS", "SUPPLIES", "CONTRACTUAL SERVICES"]
TEST_YEAR = 2025
WINDOWS = {"36 months (2022-2024)": range(2022, 2025), "84 months (2018-2024)": range(2018, 2025)}


def load(path):
    df = pd.read_csv(path, low_memory=False, usecols=[
        "DEPARTMENT", "FUND", "CHARACTER CODE DESCRIPTION", "FISCAL YEAR", "FISCAL MONTH",
        "ORIGINAL BUDGET", "YTD ACTUAL"])
    df = df[df["CHARACTER CODE DESCRIPTION"].isin(CHARACTERS)]
    df["month"] = pd.to_datetime(df["FISCAL MONTH"], format="%Y %B").dt.strftime("%Y-%m")
    df = df.rename(columns={"DEPARTMENT": "department", "CHARACTER CODE DESCRIPTION": "account",
                            "FISCAL YEAR": "year", "ORIGINAL BUDGET": "budget", "YTD ACTUAL": "actual"})
    return df


def yearly(df):
    """Per department, account and year: the annual budget and the actual by month."""
    budget = df.groupby(["department", "account", "year"]).budget.sum()
    monthly = df.groupby(["department", "account", "year", "month"]).actual.sum().reset_index()
    monthly["budget"] = monthly.set_index(["department", "account", "year"]).index.map(budget)
    return budget, monthly


def history_for(monthly, years, spread="seasonal"):
    """The history as forecast vs actual by month, with the annual budget spread 'even' or 'seasonal'."""
    h = monthly[monthly.year.isin(years)]
    # Only accounts with a budget every year and a full 12 months, so every gap is a real comparison.
    full = h.groupby(["department", "account"]).filter(
        lambda g: (g.budget > 0).all() and g.month.nunique() == 12 * len(years) and
        len(g) == 12 * len(years))
    if spread == "even":
        forecast = full.budget / 12
    else:
        # Each month's share of the year, taken from the account's OTHER years in the window, so a month's
        # own actual never shapes its own forecast. Shares are then rescaled to add up to the year's budget.
        year_total = full.groupby(["department", "account", "year"]).actual.transform("sum")
        share = (full.actual / year_total).where(year_total > 0)
        month_number = full.month.str[-2:]
        by_month = [full.department, full.account, month_number]
        others = ((share.groupby(by_month).transform("sum") - share.fillna(0))
                  / (share.groupby(by_month).transform("count") - share.notna().astype(int)))
        others = others.clip(lower=0).fillna(1 / 12)
        forecast = full.budget * others / others.groupby([full.department, full.account, full.year]).transform("sum")
    return pd.DataFrame({"department": full.department, "account": full.account, "type": "Cost",
                         "month": full.month, "forecast_usd": forecast, "actual_usd": full.actual})


def test_year_gaps(monthly, year=TEST_YEAR):
    """Each account's gap in the hidden year, after taking out what moved the whole city:
    actual / budget - 1 - the median of all accounts."""
    y = monthly[monthly.year == year].groupby(["department", "account"]).agg(actual=("actual", "sum"),
                                                                             budget=("budget", "first"))
    y = y[y.budget > 0]
    y["gap"] = y.actual / y.budget - 1
    y["own"] = y.gap - y.gap.median()
    return y


def validate(accounts, gaps):
    """Flagged vs not flagged: how often the next year's gap fell on the side the history pointed to."""
    joined = accounts.set_index(["department", "account"]).join(gaps[["own"]], how="inner")
    joined["same_side"] = np.sign(joined.own) == np.sign(joined.own_gap)
    joined["same_side_3pct"] = joined.same_side & (joined.own.abs() >= checks.MIN_OWN_GAP)
    out = {}
    for name, part in (("flagged", joined[joined.flagged]), ("not_flagged", joined[~joined.flagged])):
        out[name] = {"accounts": int(len(part)),
                     "same_side_next_year": int(part.same_side.sum()),
                     "same_side_by_3pct_or_more": int(part.same_side_3pct.sum()),
                     "share_same_side": round(float(part.same_side.mean()), 3) if len(part) else None,
                     "typical_gap_next_year": round(float(part.own.abs().median()), 3) if len(part) else None}
    flagged = joined[joined.flagged].sort_values("own_gap", key=np.abs, ascending=False)
    out["flagged_accounts"] = [
        {"department": d, "account": a, "history_gap": round(float(r.own_gap), 3),
         "months_same_side": f"{int(r.same_side_count)} of {int(r.months)}",
         "next_year_gap": round(float(r.own), 3), "repeated": bool(r.same_side)}
        for (d, a), r in flagged.iterrows()]
    return out


def through_the_app(monthly, history, plan_year=TEST_YEAR):
    """The same figures as a visitor's workbook, read by the app's flexible reader, checks and review."""
    plan = monthly[(monthly.year == plan_year) & (monthly.budget > 0)].drop_duplicates(["department", "account"])
    budget_sheet = pd.DataFrame({
        "Department": np.repeat(plan.department.to_numpy(), 12),
        "Fund": "General",
        "Expense character": np.repeat(plan.account.to_numpy(), 12),
        "Fiscal month": [f"{plan_year} {m}" for _ in range(len(plan)) for m in
                         ["January", "February", "March", "April", "May", "June", "July", "August",
                          "September", "October", "November", "December"]],
        "Original budget": np.repeat((plan.budget / 12).to_numpy(), 12),
    })
    history_sheet = history.rename(columns={"department": "Department", "account": "Expense character",
                                            "month": "Fiscal month", "forecast_usd": "Budget",
                                            "actual_usd": "Actual"}).drop(columns=["type"])
    history_sheet["Fiscal month"] = pd.to_datetime(history_sheet["Fiscal month"]).dt.strftime("%Y %B")
    book = io.BytesIO()
    with pd.ExcelWriter(book, engine="openpyxl") as xl:
        budget_sheet.to_excel(xl, sheet_name="Expense Budget", index=False)
        history_sheet.to_excel(xl, sheet_name="Budget vs Actual", index=False)
    book.seek(0)
    book.name = "baton_rouge.xlsx"
    started = time.perf_counter()
    tables, plan_read, _sheets = report.read_upload([book], plan_year=plan_year)
    review = report.build_review("Baton Rouge", *tables[:5], example=False, notes=tables[5])
    seconds = time.perf_counter() - started
    found = review["findings"]
    return {"reading": {kind: (p or {}).get("columns") for kind, p in plan_read.items() if p},
            "budget_lines": int(len(tables[0])), "history_lines": int(len(tables[3])),
            "seconds": round(seconds, 1),
            "findings": {str(k): int(v) for k, v in found.check.value_counts().items()},
            "file_error_kinds": {str(k): int(v) for k, v in found[found.check == "File errors"].kind.value_counts().items()},
            "notes": list(tables[5])}


def main(path):
    df = load(path)
    _budget, monthly = yearly(df)
    result = {"source": "City of Baton Rouge / Parish of East Baton Rouge, City-Parish Expense Budget "
                        "(data.brla.gov, dataset 5emz-4788, public domain), downloaded 2026-12-11",
              "accounts_are": "department x expense character (personal services, employee benefits, "
                              "supplies, contractual services)",
              "forecast_is": {"even": "the annual original budget spread evenly over 12 months",
                              "seasonal": "the annual original budget spread by the account's own monthly "
                                          "pattern in the other years of the history"},
              "how_chosen": "the seasonal spread was picked with 2024 hidden, then confirmed with 2025 hidden",
              "runs": {}}
    for test_year in (2024, TEST_YEAR):
        gaps = test_year_gaps(monthly, test_year)
        windows = {"36 months": range(test_year - 3, test_year), "all since 2018": range(2018, test_year)}
        for spread in ("even", "seasonal"):
            for name, years in windows.items():
                history = history_for(monthly, list(years), spread)
                started = time.perf_counter()
                accounts, _company = checks.judge_history(history)
                seconds = time.perf_counter() - started
                accounts["same_side_count"] = accounts.same_side
                v = validate(accounts, gaps)
                v.update({"history_months": int(history.month.nunique()), "accounts_judged": int(len(accounts)),
                          "history_lines": int(len(history)), "seconds": round(seconds, 1)})
                key = f"{spread} · {name} ({years[0]}-{years[-1]}) · hidden year {test_year}"
                result["runs"][key] = v
                print(f"\n{key}: {len(accounts)} accounts judged in {seconds:.1f}s")
                for part in ("flagged", "not_flagged"):
                    p = v[part]
                    print(f"  {part:12s} {p['accounts']:4d} accounts, same side in {test_year}: "
                          f"{p['same_side_next_year']} ({p['share_same_side']}), by 3%+: "
                          f"{p['same_side_by_3pct_or_more']}, typical gap {p['typical_gap_next_year']}")
    history = history_for(monthly, list(range(TEST_YEAR - 3, TEST_YEAR)), "seasonal")
    result["through_the_app"] = through_the_app(monthly, history)
    print("\nThrough the app:", json.dumps(result["through_the_app"], indent=1, default=str))
    out = Path(__file__).with_name("real_data_baton_rouge.json")
    out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1])
