# Plan Auditor

[![tests](https://github.com/brunagur/plan-auditor/actions/workflows/tests.yml/badge.svg)](https://github.com/brunagur/plan-auditor/actions/workflows/tests.yml)

**A second pair of eyes on a budget, before it is approved.**

Live app: https://brunagur-plan-auditor-streamlit-app-pxodiy.streamlit.app (example company included; your own files are read in memory and never stored).

Plan Auditor reads every line of an annual budget, checks it three ways, and shows the finance team where to look first, ranked by money. Code does every calculation. AI only writes the review memo, and code rejects any draft that contains a number not found in the results.

![Review screen](screenshots/review.png)

## The three checks

| Check | What it finds |
|---|---|
| **1 · File errors** | Lines counted twice, subtotals that don't add up, flipped signs, amounts about ten times too large, blank or text cells, missing months |
| **2 · Past forecasts** | Accounts whose actual spending keeps landing on the same side of the forecast, after removing what moved the whole company that month (prices, the exchange rate, demand). For each one, the chart shows what next year's plan asks for next to what was really spent last year |
| **3 · Assumptions** | The exchange rate, wage growth, inflation and interest rate in the plan, next to the latest figures published by the Bank of Israel and the Central Bureau of Statistics, with the effect in dollars |

## How well it works

It was tested on **100 invented company plans it had never seen**. Each plan had 20 problems planted in places and sizes drawn at random. The history had a typical monthly forecast miss of 7% and a period in which the whole company ran above or below forecast. The rules were fixed before these files were generated.

| | Result |
|---|---|
| Planted problems caught | **1,868 of 2,000 (93.4%)** |
| False alarms | 17 in 100 files |
| File errors | 1,293 of 1,300 caught |
| Past forecasts | 375 of 500 caught (88% at a 5% typical miss, 59% at 10%) |
| Assumptions | 200 of 200 caught (a direct comparison, so this says little) |

The simple rule "same side of the forecast in 10 of the last 12 months" caught fewer of the planted problems (67%). It also raised 221 false alarms when the whole company moved, because it blamed every department for a company-wide shift.

**More history helps more than more rules.** On another 100 files (seeds 3001 to 3100), the same rules with 36 months of history instead of 24 caught 86% of the biased accounts instead of 76%, and 95.8% of all planted problems instead of 93.3%, with fewer false alarms (14 instead of 16). Details in `evaluation/history_24_vs_36.json`.

**Also tried on a real city budget.** The City of Baton Rouge publishes every expense account month by month, budget and actual, from 2018 on ([public domain](https://data.brla.gov/Government/City-Parish-Expense-Budget/5emz-4788)). The city posts one annual figure per account, so the monthly forecast is that figure spread by the account's own seasonal pattern in the other years of the history. That choice was made with 2024 hidden and then confirmed with 2025 hidden, so the 2025 result was not tuned. The past forecasts check was given 2022 to 2024 (36 months, 160 department-level accounts). It flagged 40 accounts; 31 of them (78%) missed the budget the same way again in 2025, against 61% of the accounts it did not flag. With 2024 as the hidden year: 33 of 38 (87%) against 65%. Spreading the budget evenly over 12 months instead gave 68% against 59%. The app's reader took the city's own column names (`Department`, `Fund`, `Fiscal month`, `Original budget`, `Actual`) and month format (`2024 January`) without a manual mapping, and the review ran in under two seconds. A real budget is a harder test than the simulation: city spending is lumpy and one year of outcomes is a small sample. Script and details: `evaluation/real_data_baton_rouge.py` and `.json`.

**Limits:** the main test is a simulation and the real-data test is one city, not a company's books. The forecast check rarely catches a steady gap in accounts that are hard to forecast, such as events or repairs (23%). Most false alarms come from one irregular month several times larger than usual.

## Time

A review of a plan this size (1,730 lines, 36 months of history) takes an analyst about two days by hand; that is a working estimate, not a measurement. The checks run in under a second. For context, FP&A teams report spending 46% of their time collecting and validating data ([FP&A Trends Survey 2025](https://fpa-trends.com/sites/default/files/docs/FPA-Trends-Survey-2025-OneStream.pdf)), and people reviewing a spreadsheet find 50% to 80% of the errors planted in it ([Panko](http://panko.shidler.hawaii.edu/SSR/Mypapers/whatknow.htm)).

## Your own files

Every finding names the Excel cell to open (`Budget sheet, cell O22`), even when the sheet has title lines above the header or one column per month. A department total that is off by exactly what a flagged line did to it (a 10x typo, a duplicate, a value typed as text) is reported but not counted as a second amount, so the headline is not the same money twice. An amount 9 to 11 times the usual month is called out as a probable extra zero.

Any layout works: Excel (`.xlsx`, `.xlsm`, old `.xls`) or CSV (comma, semicolon or tab; UTF-8 or Windows Hebrew), one or several files, sheets with any name, one row per month, one column per month (headers as text or as real dates, quarter and total columns ignored) or months down the rows with one column per account, numbers written as `1,200`, `1.234,56` or `(300)`, your own column names (`Dept`, `GL Account`, `Period`, `Actuals`, `Mar-27`...), in English or Hebrew (`מחלקה`, `חשבון`, `חודש`, `תקציב`, `בפועל`, `ינואר 2027`), and amounts typed as text (`₪1,200`, `(1,200)`). The app guesses which sheet is the budget, the history, the subtotals, the assumptions and the public figures, shows what it understood, and lets you correct it before the checks run. Only the budget is required: each other part switches on a check, and the review says what was skipped and why. A single "budget vs actual" export also works: the forecast for the latest year (or the year you pick) is taken as the plan and the earlier months as the history. Messy sheets are fine too: title lines above the header, a blank column, one-cell notes, and "Total Sales" rows among the lines, which become the department subtotals for the check that re-adds them. A budget posted once a year (one month holds it, the others are zero) is spread over the months: evenly for the plan, and by each account's own pattern in its other years for the history. Files are read in memory and never stored; the upload limit is 100 MB. The raw Baton Rouge export (88 MB, 280,000 rows, 28 columns) goes through this path as it comes from the city's portal: 1,440 accounts judged in about ten seconds.

## How the AI is kept honest

1. The AI receives a numbered list of facts taken from the results, and nothing else.
2. It writes the memo and cites the facts behind each paragraph.
3. Code rejects the draft if any number in it is not in the facts, or if any paragraph has no source. In development, it rejected a draft that wrote "$148,000" for a fact stated as "$148K".

The memo for the example company was written once and saved, so the public demo makes no AI calls. Visitors who upload their own files can draft a memo with their own OpenAI key. The key is used for one request and then cleared.

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

The public copy runs on Streamlit Community Cloud, which puts an app to sleep after a stretch without visitors. A scheduled GitHub Actions job (`.github/workflows/keep_awake.yml`) opens it in a browser every four hours and presses the wake-up button if needed.

| File | Purpose |
|---|---|
| `checks.py` | The three checks, pure calculation |
| `reader.py` | Reads budgets in any layout: guesses sheets and columns, turns months-as-columns into rows |
| `report.py`, `app_pages/` | The two screens |
| `memo_docx.py`, `excel_export.py` | The Word memo and the Excel export with flagged rows marked |
| `ai_memo.py` | The AI memo and the rules that check it |
| `make_test_data.py` | Builds the example company and the random test files |
| `evaluate.py` | The test on 100 unseen files (`python evaluate.py`) |
| `evaluation/real_data_baton_rouge.py` | The out-of-sample test on a real city budget (takes the city's CSV as its argument) |

## Data

The company (Demo Foods Ltd) and every amount in its plan are invented. The public figures are real and dated, each with its source link, in `data/public_figures.csv`. When a visitor uploads a plan with assumptions but no public figures, the exchange rate and the interest rate are fetched from the Bank of Israel's open data service at that moment (`public_figures.py`; four-second timeout, saved figures as the fallback). `python public_figures.py` refreshes the CSV.

## Tests

`pytest` runs the reader on other layouts, the three checks on an invented plan with known planted problems, the memo rules, and the exports. GitHub Actions runs them on every push.
