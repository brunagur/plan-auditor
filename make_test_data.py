"""Build Plan Auditor test files: an invented company, everything in US dollars.

Two uses:

  python make_test_data.py   writes the example files into the folder "data"
  build_case(seed, ...)      builds one test file in memory, with the 20 problems planted in
                             places and sizes drawn at random (evaluate.py uses it for the fair test)

The example files:

  budget_fy2027.xlsx         the plan to review (sheets: Budget, Subtotals, Assumptions)
  history_36m.xlsx           forecast vs actual, January 2024 to December 2026
  public_figures.csv         the latest published figures for the assumptions check (real, with sources)
  planted_problems.csv       the answer key: the 20 problems planted on purpose

The company and every amount in the plan are invented. The public figures are real (see PUBLIC_FIGURES);
the random test files draw their own invented ones.
The same seed always produces the same files.
"""
from pathlib import Path

import numpy as np
import pandas as pd

DEMO_SEED = 2027
DEMO_TYPICAL_MISS = 0.06  # a regular account misses its monthly forecast by about 6%
OUT = Path(__file__).resolve().parent / "data"

PLAN_MONTHS = [f"2027-{m:02d}" for m in range(1, 13)]
TEST_HISTORY_YEARS = (2025, 2026)          # the random test files: 24 months (what the fair test measured)
EXAMPLE_HISTORY_YEARS = (2024, 2025, 2026)  # the example company: 36 months (what the app recommends)
HISTORY_MONTHS = [f"{y}-{m:02d}" for y in TEST_HISTORY_YEARS for m in range(1, 13)]
GROWTH = {2024: 0.88, 2025: 0.92, 2026: 0.96}  # each year's forecast as a share of the 2027 plan
SERIES = ["department", "cost_center", "account"]


def history_months(years):
    return [f"{y}-{m:02d}" for y in years for m in range(1, 13)]

# department -> cost centers, and account -> (type, monthly base in USD per cost center, paid in)
# A negative base is a rebate: it reduces revenue (customer rebates) or cost (supplier rebates).
COMPANY = {
    "Sales": {
        "centers": ["Israel", "Europe", "North America", "Food service", "Online"],
        "accounts": {
            "Revenue": ("Revenue", 2_400_000, "by center"),
            "Customer rebates": ("Revenue", -96_000, "by center"),
            "Salaries": ("Cost", 62_000, "by center"),
            "Commissions": ("Cost", 36_000, "by center"),
            "Travel": ("Cost", 9_000, "USD"),
            "Trade shows": ("Cost", 7_000, "USD"),
        },
    },
    "Marketing": {
        "centers": ["Brand", "Digital", "Trade marketing", "Research"],
        "accounts": {
            "Salaries": ("Cost", 48_000, "ILS"),
            "Media": ("Cost", 95_000, "USD"),
            "Agencies": ("Cost", 30_000, "USD"),
            "Promotions": ("Cost", 55_000, "ILS"),
            "Events": ("Cost", 14_000, "ILS"),
            "Software": ("Cost", 6_000, "USD"),
        },
    },
    "Operations": {
        "centers": ["Plant North", "Plant South", "Quality", "Procurement", "Maintenance"],
        "accounts": {
            "Salaries": ("Cost", 210_000, "ILS"),
            "Raw materials": ("Cost", 820_000, "USD"),
            "Packaging": ("Cost", 160_000, "USD"),
            "Energy": ("Cost", 70_000, "ILS"),
            "Repairs": ("Cost", 28_000, "ILS"),
            "Supplier rebates": ("Cost", -32_000, "USD"),
        },
    },
    "Logistics": {
        "centers": ["Warehouse North", "Warehouse South", "Distribution", "Export"],
        "accounts": {
            "Salaries": ("Cost", 95_000, "ILS"),
            "Freight": ("Cost", 185_000, "USD"),
            "Fuel": ("Cost", 42_000, "ILS"),
            "Fleet leases": ("Cost", 30_000, "ILS"),
            "Storage": ("Cost", 38_000, "ILS"),
            "Customs": ("Cost", 16_000, "USD"),
        },
    },
    "R&D": {
        "centers": ["Product development", "Food science", "Pilot plant", "Regulatory"],
        "accounts": {
            "Salaries": ("Cost", 88_000, "ILS"),
            "Lab materials": ("Cost", 15_000, "USD"),
            "Contractors": ("Cost", 22_000, "USD"),
            "Equipment": ("Cost", 12_000, "USD"),
            "Software": ("Cost", 7_000, "USD"),
        },
    },
    "G&A": {
        "centers": ["Finance", "HR", "IT", "Legal", "Facilities"],
        "accounts": {
            "Salaries": ("Cost", 72_000, "ILS"),
            "Office lease": ("Cost", 15_000, "ILS"),
            "Software": ("Cost", 18_000, "USD"),
            "Professional fees": ("Cost", 20_000, "ILS"),
            "Insurance": ("Cost", 9_000, "ILS"),
        },
    },
}

SHEKEL_SALES_CENTERS = {"Israel", "Food service"}  # sold and paid in shekels
SEASONAL_ACCOUNTS = {"Revenue", "Customer rebates", "Raw materials", "Packaging", "Freight"}

# Not every account behaves the same way, in the plan or in the forecast.
STEADY = {"Salaries", "Office lease", "Fleet leases", "Insurance"}         # contracts: small misses
UNEVEN = {"Repairs", "Professional fees", "Contractors", "Lab materials"}  # every month, very different sizes
OCCASIONAL = {"Trade shows", "Events", "Equipment"}                        # spending only in some months

# The example file: where the 20 problems sit. The fair test draws its own places and sizes.
DEMO_PLANTS = {
    # line counted twice: (line, where in the sheet the copy lands)
    "duplicate": [(("Sales", "Online", "Commissions", "2027-03"), 410),
                  (("G&A", "Facilities", "Office lease", "2027-07"), 975),
                  (("Operations", "Plant South", "Packaging", "2027-10"), 1500)],
    "sign": [("Operations", "Procurement", "Supplier rebates", "2027-05"),
             ("Logistics", "Export", "Customs", "2027-09")],
    "large": [("G&A", "IT", "Software", "2027-04"),
              ("Marketing", "Brand", "Promotions", "2027-11")],
    "missing": [("R&D", "Pilot plant", "Software", "2027-08")],
    "blank": [("Logistics", "Warehouse North", "Storage", "2027-02")],
    "text": [("Marketing", "Digital", "Agencies", "2027-06")],
    # (department, month, how far the stated subtotal is from the sum of its lines)
    "subtotal": [("Sales", "2027-06", 95_000.0), ("Operations", "2027-12", -40_000.0),
                 ("R&D", "2027-03", 12_500.0)],
}
# (department, account) -> how far real spending runs from the forecast, month after month
DEMO_BIAS = {
    ("Marketing", "Media"): 0.14,
    ("Logistics", "Freight"): 0.08,
    ("R&D", "Salaries"): -0.11,
    ("Sales", "Travel"): 0.10,
    ("G&A", "Software"): 0.07,
}
# name, plan value of the example company, latest published figure, unit, source
DEMO_ASSUMPTIONS = [
    ("Shekels per dollar", 3.45, 3.285, "ILS per USD", "Bank of Israel"),
    ("Wage growth", 3.0, 4.9, "% per year", "Central Bureau of Statistics"),
    ("Inflation", 1.5, 1.1, "% per year", "Central Bureau of Statistics"),
    ("Interest rate", 3.25, 3.25, "% per year", "Bank of Israel"),
]
# Where each published figure comes from. Checked on 10 December 2026; update before publishing again.
PUBLIC_FIGURES = {
    "Shekels per dollar": ("Representative rate, 10 Dec 2026",
                           "https://www.boi.org.il/en/economic-roles/financial-markets/exchange-rates/"),
    "Wage growth": ("Average monthly wage, Oct 2026 vs Oct 2025 (reported by Globes, 3 Dec 2026)",
                    "https://en.globes.co.il/en/article-average-wage-in-israel-up-49-1001566200"),
    "Inflation": ("Consumer price index, 12 months to Oct 2026 (reported by The Jerusalem Post, 16 Nov 2026)",
                  "https://www.jpost.com/business-and-innovation/article-915002"),
    "Interest rate": ("Policy rate, decision of 23 Nov 2026",
                      "https://www.boi.org.il/en/communication-and-publications/press-releases/"),
}
DEMO_PLANTED_ASSUMPTIONS = {"Shekels per dollar", "Wage growth"}

PROBLEM_NAMES = {
    "duplicate": "Line counted twice",
    "sign": "Sign flipped",
    "large": "Extra zero: ten times the intended amount",
    "missing": "Month missing from the account",
    "blank": "Amount left blank",
    "text": "Amount typed as text, so it is not summed",
}


# ---------- the clean company ----------

def paid_in(center, rule):
    if rule != "by center":
        return rule
    return "ILS" if center in SHEKEL_SALES_CENTERS else "USD"


def season(account, month_number):
    if account not in SEASONAL_ACCOUNTS:
        return 1.0
    return 1.0 + 0.08 * np.sin((month_number - 3) / 12 * 2 * np.pi)


def noise_factor(account):
    """How hard the account is to forecast, next to a regular one."""
    if account in STEADY:
        return 0.4
    if account in UNEVEN or account in OCCASIONAL:
        return 2.0
    return 1.0


def build_plan(rng):
    """The plan before any problem is planted.

    Also returns each department account's usual amount by month of the year, which the history needs.
    """
    rows, usual_by_month = [], {}
    for department, spec in COMPANY.items():
        for account, (kind, base, rule) in spec["accounts"].items():
            total = np.zeros(12)
            for center in spec["centers"]:
                size = base * rng.uniform(0.6, 1.4)
                if account in OCCASIONAL:
                    count = int(rng.integers(2, 6))
                    months = sorted(int(m) for m in rng.choice(12, size=count, replace=False))
                    usual = {m: size * 12 / count * rng.uniform(0.6, 1.4) for m in months}
                elif account in UNEVEN:
                    usual = {m: size * rng.lognormal(0, 0.45) for m in range(12)}
                else:
                    usual = {m: size * season(account, m + 1) for m in range(12)}
                for m, amount in usual.items():
                    total[m] += amount
                    rows.append({
                        "department": department,
                        "cost_center": center,
                        "account": account,
                        "type": kind,
                        "paid_in": paid_in(center, rule),
                        "month": PLAN_MONTHS[m],
                        "amount_usd": float(round(amount * (1 + rng.normal(0, 0.02)), -2)),
                    })
            usual_by_month[(department, account)] = total
    return pd.DataFrame(rows), usual_by_month


def company_wide_movement(rng, months=None):
    """What moved every department at once, month by month.

    Small monthly swings, plus one stretch of 6 to 10 months when the whole company ran 4% to 6%
    above or below forecast: the mark a price shock or a currency move leaves on the books.
    """
    months = months or HISTORY_MONTHS
    movement = rng.normal(0, 0.015, len(months))
    length = int(rng.integers(6, 11))
    start = int(rng.integers(0, len(months) - length + 1))
    movement[start:start + length] += rng.choice([-1, 1]) * rng.uniform(0.04, 0.06)
    return movement


def build_history(rng, usual_by_month, typical_miss, macro, biases, months=None):
    """Forecast vs actual for every department account, month by month (24 months unless told otherwise).

    typical_miss  how far a regular account lands from its monthly forecast, on average (0.06 = 6%)
    macro         whether a company-wide movement is added on top
    biases        (department, account) -> the planted gap that repeats every month

    The random draws are made in the same order whatever the settings, so the same seed gives the
    same luck at every noise level and with or without the company-wide movement.
    """
    months = months or HISTORY_MONTHS
    spread = typical_miss * np.sqrt(np.pi / 2)  # the standard deviation that gives that average miss
    movement = company_wide_movement(rng, months) * (1 if macro else 0)
    rows = []
    for (department, account), usual in usual_by_month.items():
        kind = COMPANY[department]["accounts"][account][0]
        bias = biases.get((department, account), 0.0)
        follows = rng.uniform(0.5, 1.5)  # how strongly this account follows the company-wide movement
        luck = rng.normal(0, 1, len(months))
        forecast_wobble = rng.normal(0, 0.02, len(months))
        for t, month in enumerate(months):
            base = usual[int(month[5:]) - 1]
            if base == 0:
                continue  # nothing planned and nothing spent that month
            growth = GROWTH.get(int(month[:4]), 0.96)
            forecast = base * growth * (1 + forecast_wobble[t])
            actual = forecast * (1 + bias + follows * movement[t] + spread * noise_factor(account) * luck[t])
            rows.append({
                "department": department,
                "account": account,
                "type": kind,
                "month": month,
                "forecast_usd": float(round(forecast, -2)),
                "actual_usd": float(round(actual, -2)),
            })
    return pd.DataFrame(rows)


# ---------- choosing where the problems go ----------

def draw_plants(budget, rng):
    """Draw at random where the 13 file problems go. Every line problem lands in a different account."""
    months_in = budget.groupby(SERIES, sort=False).month.agg(list)
    series = [months_in.index[i] for i in rng.permutation(len(months_in))]
    # A missing month is only an error where the account has every other month.
    complete = next(s for s in series if len(months_in[s]) == len(PLAN_MONTHS))
    rest = [s for s in series if s != complete]

    def line(s):
        return (*s, str(rng.choice(months_in[s])))

    cells = [(d, m) for d in COMPANY for m in PLAN_MONTHS]
    subtotal = []
    for i in rng.choice(len(cells), size=3, replace=False):
        size = float(np.round(np.exp(rng.uniform(np.log(100), np.log(150_000)))))
        subtotal.append((*cells[i], float(rng.choice([-1, 1])) * size))
    return {
        "duplicate": [(line(s), int(rng.integers(0, len(budget)))) for s in rest[0:3]],
        "sign": [line(s) for s in rest[3:5]],
        "large": [line(s) for s in rest[5:7]],
        "missing": [line(complete)],
        "blank": [line(rest[7])],
        "text": [line(rest[8])],
        "subtotal": subtotal,
    }


def draw_biases(rng):
    """Five department accounts whose real spending runs 5% to 15% above or below forecast."""
    accounts = [(d, a) for d, spec in COMPANY.items() for a in spec["accounts"]]
    chosen = rng.choice(len(accounts), size=5, replace=False)
    return {accounts[i]: float(rng.choice([-1, 1]) * rng.uniform(0.05, 0.15)) for i in chosen}


def draw_assumptions(rng):
    """Two of the four assumptions are set clearly away from the public figure; the others stay close."""
    planted = {DEMO_ASSUMPTIONS[i][0] for i in rng.choice(len(DEMO_ASSUMPTIONS), size=2, replace=False)}
    table = []
    for name, plan, _public, unit, source in DEMO_ASSUMPTIONS:
        side = rng.choice([-1, 1])
        if unit == "ILS per USD":
            gap = rng.uniform(0.03, 0.10) if name in planted else rng.uniform(0, 0.015)
            public = round(plan / (1 + side * gap), 2)
        else:
            gap = rng.uniform(0.6, 2.0) if name in planted else rng.uniform(0, 0.4)
            public = round(plan + side * gap, 1)
        table.append((name, plan, float(public), unit, source))
    return table, planted


# ---------- planting ----------

def find(df, department, center, account, month):
    hit = df.index[(df.department == department) & (df.cost_center == center)
                   & (df.account == account) & (df.month == month)]
    assert len(hit) == 1, (department, center, account, month, len(hit))
    return hit[0]


def plant_line_problems(budget, plants):
    """Plant the ten problems that live in single budget lines. Returns the new sheet and notes."""
    df = budget.copy()
    df["amount_usd"] = df["amount_usd"].astype(object)
    df["_tag"] = ""
    notes = {}  # id -> (kind, line, effect on the file's total)

    # Lines counted twice: the copy lands somewhere else in the sheet.
    for n, (key, position) in enumerate(plants["duplicate"], start=1):
        tag = f"F{n}"
        i = find(df, *key)
        df.loc[i, "_tag"] = tag + "a"
        copy = df.loc[[i]].copy()
        copy["_tag"] = tag + "b"
        notes[tag] = ("duplicate", key, float(df.loc[i, "amount_usd"]))
        df = pd.concat([df.iloc[:position], copy, df.iloc[position:]], ignore_index=True)

    changes = {
        "sign": (lambda v: -v, lambda v: -2 * v),
        "large": (lambda v: v * 10, lambda v: 9 * v),
        "blank": (lambda v: None, lambda v: -v),
        "text": (lambda v: f"{v:,.0f}", lambda v: -v),
    }
    tags = {"sign": ["F7", "F8"], "large": ["F9", "F10"], "blank": ["F12"], "text": ["F13"]}
    for kind, (change, effect) in changes.items():
        for tag, key in zip(tags[kind], plants[kind]):
            i = find(df, *key)
            before = float(df.loc[i, "amount_usd"])
            df.loc[i, "amount_usd"] = change(before)
            df.loc[i, "_tag"] = tag
            notes[tag] = (kind, key, effect(before))

    # A month missing from one account: the line is simply not there.
    key = plants["missing"][0]
    i = find(df, *key)
    notes["F11"] = ("missing", key, -float(df.loc[i, "amount_usd"]))
    same = df[(df.department == key[0]) & (df.cost_center == key[1]) & (df.account == key[2])]
    before = same.index[same.month < key[3]]
    neighbour = before.max() if len(before) else same.index[same.month > key[3]].min()
    df.loc[neighbour, "_tag"] = "F11 after" if len(before) else "F11 before"
    df = df.drop(index=i).reset_index(drop=True)
    return df, notes


def as_number(value):
    """How a spreadsheet sum sees a cell: text and blanks count as zero."""
    return float(value) if isinstance(value, (int, float)) and not pd.isna(value) else 0.0


def build_subtotals(df, plants):
    """Department cost totals as stated in the file, with three that do not add up."""
    costs = df[df.type == "Cost"].copy()
    costs["n"] = costs.amount_usd.map(as_number)
    sub = costs.groupby(["department", "month"], sort=False)["n"].sum().reset_index()
    sub = sub.rename(columns={"n": "stated_total_costs_usd"})
    notes = {}
    for tag, (department, month, delta) in zip(["F4", "F5", "F6"], plants["subtotal"]):
        i = sub.index[(sub.department == department) & (sub.month == month)][0]
        sub.loc[i, "stated_total_costs_usd"] += delta
        notes[tag] = (department, month, delta, i + 2)
    return sub, notes


def answer_key(df, line_notes, sub_notes, biases, assumptions, planted_assumptions, history_length=24):
    """One row per planted problem. "kind" and "key" are written the way the checks write them."""
    rows = []
    for tag in ["F1", "F2", "F3", "F7", "F8", "F9", "F10", "F11", "F12", "F13"]:
        kind, key, effect = line_notes[tag]
        if kind == "missing":
            tagged = df.index[df._tag.str.startswith("F11")][0]
            where = f"Budget sheet, {df._tag[tagged].split()[1]} row {tagged + 2} (the {key[3]} line is not there)"
        else:
            found = [int(i) + 2 for i in df.index[df._tag.isin([tag, tag + "a", tag + "b"])]]
            where = "Budget sheet, row" + ("s " if len(found) > 1 else " ") + " and ".join(map(str, found))
        rows.append((tag, "File errors", kind, PROBLEM_NAMES[kind], " / ".join(key), where, "", round(effect), None))
    for tag in ["F4", "F5", "F6"]:
        department, month, delta, row = sub_notes[tag]
        rows.append((tag, "File errors", "subtotal", "Subtotal does not add up", f"{department} / {month}",
                     f"Subtotals sheet, row {row}", "", round(delta), None))
    for n, ((department, account), bias) in enumerate(biases.items(), start=1):
        side = "above" if bias > 0 else "below"
        rows.append((f"B{n}", "Past forecasts", "bias", f"Actual runs {abs(bias):.0%} {side} the forecast",
                     f"{department} / {account}", f"History sheet, all {history_length} months", "", None, bias))
    n = 0
    for name, plan, public, unit, _source in assumptions:
        if name in planted_assumptions:
            n += 1
            rows.append((f"A{n}", "Assumptions", "assumption", "Plan differs from the public figure",
                         name, "Assumptions sheet", f"plan {plan}, public {public} ({unit})", None, None))
    key = pd.DataFrame(rows, columns=["id", "check", "kind", "problem", "key", "where", "detail",
                                      "effect_on_total_usd", "planted_gap"])
    order = {"File errors": 0, "Past forecasts": 1, "Assumptions": 2}
    key["_o"] = key.check.map(order)
    key["_n"] = key.id.str[1:].astype(int)
    return key.sort_values(["_o", "_n"]).drop(columns=["_o", "_n"]).reset_index(drop=True)


# ---------- one complete test file ----------

def history_rng(seed):
    return np.random.default_rng([seed, 2])


def build_case(seed, typical_miss=DEMO_TYPICAL_MISS, macro=True, random_plants=True,
               history_years=TEST_HISTORY_YEARS):
    """One complete test file in memory: plan, subtotals, assumptions, history and the answer key."""
    months = history_months(history_years)
    rng = np.random.default_rng([seed, 1])
    clean, usual_by_month = build_plan(rng)
    if random_plants:
        plants = draw_plants(clean, rng)
        biases = draw_biases(rng)
        assumption_table, planted_assumptions = draw_assumptions(rng)
    else:
        plants, biases = DEMO_PLANTS, DEMO_BIAS
        assumption_table, planted_assumptions = DEMO_ASSUMPTIONS, DEMO_PLANTED_ASSUMPTIONS

    budget, line_notes = plant_line_problems(clean, plants)
    subtotals, sub_notes = build_subtotals(budget, plants)
    key = answer_key(budget, line_notes, sub_notes, biases, assumption_table, planted_assumptions, len(months))
    assumptions = pd.DataFrame([(n, p, u) for n, p, _s, u, _src in assumption_table],
                               columns=["assumption", "plan_value", "unit"])
    if random_plants:
        figures = [(n, s, u, src, "invented for the test", "") for n, _p, s, u, src in assumption_table]
    else:
        figures = [(n, s, u, src, *PUBLIC_FIGURES[n]) for n, _p, s, u, src in assumption_table]
    public = pd.DataFrame(figures, columns=["assumption", "public_value", "unit", "source", "as_of", "link"])
    history = build_history(history_rng(seed), usual_by_month, typical_miss, macro, biases, months)
    return {"budget": budget.drop(columns="_tag"), "subtotals": subtotals, "assumptions": assumptions,
            "public": public, "history": history, "key": key,
            "usual_by_month": usual_by_month, "biases": biases}


# ---------- the example files ----------

def widen(sheet):
    for column in sheet.columns:
        longest = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(max(12, longest + 2), 40)
    sheet.freeze_panes = "A2"


def main():
    case = build_case(DEMO_SEED, random_plants=False, history_years=EXAMPLE_HISTORY_YEARS)
    OUT.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUT / "budget_fy2027.xlsx", engine="openpyxl") as writer:
        case["budget"].to_excel(writer, sheet_name="Budget", index=False)
        case["subtotals"].to_excel(writer, sheet_name="Subtotals", index=False)
        case["assumptions"].to_excel(writer, sheet_name="Assumptions", index=False)
        for sheet in writer.sheets.values():
            widen(sheet)
    with pd.ExcelWriter(OUT / "history_36m.xlsx", engine="openpyxl") as writer:
        case["history"].to_excel(writer, sheet_name="History", index=False)
        widen(writer.sheets["History"])
    case["public"].to_csv(OUT / "public_figures.csv", index=False)
    case["key"].to_csv(OUT / "planted_problems.csv", index=False)

    lines = case["budget"].drop_duplicates(SERIES + ["month"])
    amount = pd.to_numeric(lines.amount_usd, errors="coerce")
    print(f"Budget lines: {len(case['budget']):,}   history lines: {len(case['history']):,}   "
          f"planted problems: {len(case['key'])}")
    print(f"Plan, as filed: revenue ${amount[lines.type == 'Revenue'].sum():,.0f}, "
          f"costs ${amount[lines.type == 'Cost'].sum():,.0f}")
    print(case["key"].check.value_counts().to_string())
    print("Files written to", OUT)


if __name__ == "__main__":
    main()
