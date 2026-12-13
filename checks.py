"""The three Plan Auditor checks. Pure calculation: no AI is used anywhere in this file.

  1. File errors     problems inside the budget file itself
  2. Past forecasts  accounts where the actual keeps landing on the same side of the forecast
  3. Assumptions     plan assumptions that differ from the public figure

Every check returns a list of findings. A finding is a dict with:
  check       which of the three checks found it
  kind        a short code for the type of problem (duplicate, sign, large, missing, blank, text,
              subtotal, bias, assumption)
  problem     what is wrong, in plain words
  key         what it is about, e.g. "Sales / Online / Trade shows / 2027-03"
  where       where to look in the file
  amount_usd  how much money is in question (always positive), or None when it cannot be sized
  note        one sentence with the numbers behind the finding
"""
import math

import numpy as np
import pandas as pd

LINE = ["department", "cost_center", "account", "month"]

# File errors
MAX_MISSING_MONTHS = 2    # a gap counts as "missing" only when the account has nearly every other month
LARGE_AMOUNT_FACTOR = 4   # an amount this many times the account's usual month is called out...
LARGE_AMOUNT_SPREADS = 4  # ...unless the account's months normally differ that much from each other
MIN_MONTHS_TO_JUDGE = 3   # an account with fewer amounts than this has no "usual month" to compare with
MIN_MONTHS_FOR_SIGN = 6   # with fewer, the usual sign is taken from the same account across the department

# Past forecasts: an account is flagged only when both are true.
FILE_FALSE_ALARM_RATE = 0.05  # a file with no real bias should get a flag here at most 1 time in 20
MIN_OWN_GAP = 0.03            # and the account's own gap is at least 3% of its forecast
MIN_HISTORY_MONTHS = 12       # accounts with less history than this are not judged
MIN_ACCOUNTS_FOR_COMPANY = 8  # with fewer accounts there is no reliable company-wide movement to take out

# Assumptions: how far the plan may sit from the public figure and still count as a match.
FX_TOLERANCE = 0.02          # exchange rate: 2%
RATE_TOLERANCE_POINTS = 0.5  # yearly rates: half a percentage point


# ---------- loading ----------

def prepare(budget, subtotals):
    """Add what the checks need: the spreadsheet row of each line and the amount as a number."""
    budget = budget.copy()
    if "row" not in budget.columns:  # the reader keeps the row of the file; a plain table counts from the top
        budget["row"] = budget.index + 2  # the row a person sees in the spreadsheet
    budget["amount"] = pd.to_numeric(budget["amount_usd"], errors="coerce")
    subtotals = subtotals.copy()
    if "row" not in subtotals.columns:
        subtotals["row"] = subtotals.index + 2
    if "sheet" not in subtotals.columns:
        subtotals["sheet"] = "Subtotals sheet"
    return budget, subtotals


def load_plan(path):
    """Read the budget workbook. Returns (budget, subtotals, assumptions)."""
    budget, subtotals = prepare(pd.read_excel(path, sheet_name="Budget"),
                                pd.read_excel(path, sheet_name="Subtotals"))
    return budget, subtotals, pd.read_excel(path, sheet_name="Assumptions")


def load_history(path):
    return pd.read_excel(path, sheet_name="History")


def _finding(check, kind, problem, key, where, amount, note):
    amount = None if amount is None or pd.isna(amount) else abs(float(amount))
    return {"check": check, "kind": kind, "problem": problem, "key": key, "where": where,
            "amount_usd": amount, "note": note}


def _signed(amount):
    """+$1,200 or -$1,200."""
    return f"{'+' if amount >= 0 else '-'}${abs(amount):,.0f}"


def _line_key(r):
    return f"{r.department} / {r.cost_center} / {r.account} / {r.month}"


def _rows(rows):
    rows = [int(r) for r in rows]
    return "Budget sheet, row " + str(rows[0]) if len(rows) == 1 else "Budget sheet, rows " + " and ".join(map(str, rows))


# ---------- check 1: file errors ----------

def check_file(budget, subtotals):
    out = []
    check = "File errors"
    is_text = budget.amount_usd.map(lambda v: isinstance(v, str))
    is_blank = budget.amount_usd.isna()
    usual = budget.groupby(LINE[:3]).amount.transform("median")

    for r in budget[is_blank].itertuples():
        out.append(_finding(check, "blank", "Amount left blank", _line_key(r), _rows([r.row]), usual[r.Index],
                            f"The account's usual month is ${abs(usual[r.Index]):,.0f}."))
    for r in budget[is_text].itertuples():
        out.append(_finding(check, "text", "Amount typed as text, so it is not summed", _line_key(r),
                            _rows([r.row]), usual[r.Index],
                            f"The cell holds the text '{r.amount_usd}', not a number."))

    repeated = budget[budget.duplicated(LINE, keep=False)]
    for _, g in repeated.groupby(LINE, sort=False):
        first = g.iloc[0]
        extra = first.amount * (len(g) - 1) if pd.notna(first.amount) else None
        out.append(_finding(check, "duplicate", "Line counted twice", _line_key(first), _rows(g.row), extra,
                            f"The same department, cost center, account and month appear {len(g)} times."))

    all_months = sorted(budget.month.unique())
    once = budget.drop_duplicates(LINE)
    # The sign an account normally has in its department: used where one cost center has too few months.
    department_usual = once.groupby(["department", "account"]).amount.median()
    # How much an account's months normally differ from each other, as a ratio. Measured over all the
    # department's cost centers together, so one cost center's 12 months do not have to carry it alone.
    center_usual = once.groupby(LINE[:3]).amount.transform("median")
    off_usual = np.log((once.amount / center_usual).abs().where(lambda x: x > 0)).abs()
    usual_spread = 1.4826 * off_usual.groupby([once.department, once.account]).median()
    for (department, center, account), g in once.groupby(LINE[:3], sort=False):
        have = set(g.month)
        numbers = g.dropna(subset=["amount"])
        absent = [m for m in all_months if m not in have]
        # Accounts with spending in only a few months (a trade show, a machine) are not missing anything.
        if len(absent) <= MAX_MISSING_MONTHS:
            for month in absent:
                before = g[g.month < month]
                after_row = int(before.row.max()) if len(before) else int(g.row.min())
                out.append(_finding(check, "missing", "Month missing from the account",
                                    f"{department} / {center} / {account} / {month}",
                                    f"Budget sheet, after row {after_row}", numbers.amount.median(),
                                    f"The account has {len(have)} of {len(all_months)} months."))
        values = numbers.amount.to_numpy(float)
        own_sign = len(values) >= MIN_MONTHS_FOR_SIGN
        for i, r in enumerate(numbers.itertuples()):
            others = np.delete(values, i)
            # The usual sign comes from many amounts, so one flipped line cannot drag its neighbours along.
            reference = float(np.median(others)) if own_sign else float(department_usual[(department, account)])
            # The usual size ignores signs, for the same reason.
            size = float(np.median(np.abs(others))) if len(others) else float("nan")
            if r.amount * reference < 0:
                usual = math.copysign(size, reference) if size == size else reference
                out.append(_finding(check, "sign", "Sign flipped", _line_key(r), _rows([r.row]), 2 * r.amount,
                                    f"Entered as {r.amount:,.0f}; the usual amount is around {usual:,.0f}."))
                continue
            if len(values) < MIN_MONTHS_TO_JUDGE or not size > 0:
                continue
            spread = usual_spread.get((department, account), 0.0)
            limit = max(LARGE_AMOUNT_FACTOR, math.exp(LARGE_AMOUNT_SPREADS * (0.0 if np.isnan(spread) else spread)))
            times = abs(r.amount) / size
            if times > limit:
                out.append(_finding(check, "large", f"Amount about {times:.0f} times the usual month",
                                    _line_key(r), _rows([r.row]), abs(r.amount) - size,
                                    f"Entered as {r.amount:,.0f}; the other months are around "
                                    f"{math.copysign(size, r.amount):,.0f}."))

    # A spreadsheet sum skips blanks and text, so the stated subtotal is compared with that same sum.
    # A department's stated total may cover its costs only or all its lines (costs and revenue): either is fine.
    costs = budget[budget.type == "Cost"]
    summed = costs.groupby(["department", "month"]).amount.sum()
    summed_all = budget.groupby(["department", "month"]).amount.sum()
    for s in subtotals.itertuples():
        gap = s.stated_total_costs_usd - summed.get((s.department, s.month), 0.0)
        gap_all = s.stated_total_costs_usd - summed_all.get((s.department, s.month), 0.0)
        if abs(gap_all) < abs(gap):
            gap = gap_all
        if abs(gap) > 1:
            out.append(_finding(check, "subtotal", "Subtotal does not add up", f"{s.department} / {s.month}",
                                f"{s.sheet}, row {s.row}", gap,
                                f"Stated {s.stated_total_costs_usd:,.0f}; the lines add up to "
                                f"{s.stated_total_costs_usd - gap:,.0f}."))
    return out


# ---------- check 2: past forecasts ----------

def chance_of_gap_this_steady(t, months):
    """How often pure luck gives an average gap this steady (Student's t test, two-sided)."""
    df = months - 1
    x = np.linspace(0.0, abs(t), 4001)
    density = (1 + x ** 2 / df) ** (-(df + 1) / 2)
    area = float(((density[1:] + density[:-1]) / 2 * np.diff(x)).sum())
    scale = math.gamma((df + 1) / 2) / (math.sqrt(df * math.pi) * math.gamma(df / 2))
    return max(0.0, 1 - 2 * scale * area)


def forecast_gaps(history, leave_out=()):
    """Month by month: how far each account landed from its forecast, and how much of that is its own.

    gap      actual / forecast - 1
    company  the middle gap of all accounts that month: what moved the whole company at once
             (prices, the exchange rate, demand), which says nothing about one department.
             Accounts in leave_out do not take part in it.
    own      gap - company
    """
    h = history[history.forecast_usd != 0].copy()
    h["gap"] = h.actual_usd / h.forecast_usd - 1
    name = pd.Series(list(zip(h.department, h.account)), index=h.index)
    rest = h[~name.isin(set(leave_out))]
    if rest.groupby(["department", "account"]).ngroups >= MIN_ACCOUNTS_FOR_COMPANY:
        h["company"] = h.month.map(rest.groupby("month").gap.median()).fillna(0.0)
    else:
        h["company"] = 0.0
    h["own"] = h.gap - h.company
    return h


def _steady_gaps(gaps):
    """The accounts whose own gap is too steady to be luck: {(department, account): its monthly rows}."""
    groups = [(k, g) for k, g in gaps.groupby(["department", "account"], sort=False)
              if len(g) >= MIN_HISTORY_MONTHS]
    if not groups:
        return {}
    # The more accounts are judged, the stricter each one's test, so the whole file keeps the same odds.
    allowed_chance = FILE_FALSE_ALARM_RATE / len(groups)
    flagged = {}
    for key, g in groups:
        mean, spread = g.own.mean(), g.own.std(ddof=1)
        if spread == 0 or abs(mean) < MIN_OWN_GAP:
            continue
        if chance_of_gap_this_steady(mean / (spread / math.sqrt(len(g))), len(g)) < allowed_chance:
            flagged[key] = g
    return flagged


def judge_history(history):
    """Every account with enough history: its own average gap and whether it is flagged.

    Returns (accounts, company): one row per account, and the company-wide movement month by month.

    Two passes: the accounts flagged in the first one are left out when the company-wide movement is
    measured again, so a few biased accounts cannot shift the yardstick used for everyone else.
    """
    first = _steady_gaps(forecast_gaps(history))
    gaps = forecast_gaps(history, leave_out=first)
    flagged = _steady_gaps(gaps)
    rows = []
    for (department, account), g in gaps.groupby(["department", "account"], sort=False):
        if len(g) < MIN_HISTORY_MONTHS:
            continue
        mean = g.own.mean()
        rows.append({"department": department, "account": account, "type": g["type"].iloc[0],
                     "months": len(g), "own_gap": mean,
                     "same_side": int((g.own > 0).sum()) if mean > 0 else int((g.own < 0).sum()),
                     "flagged": (department, account) in flagged})
    accounts = pd.DataFrame(rows, columns=["department", "account", "type", "months", "own_gap",
                                           "same_side", "flagged"])
    company = gaps.drop_duplicates("month").set_index("month").company.sort_index()
    return accounts, company


def check_history(history, budget):
    out = []
    accounts, _company = judge_history(history)
    plan = budget.drop_duplicates(LINE).groupby(["department", "account"]).amount.sum()
    for a in accounts[accounts.flagged].itertuples():
        side = "above" if a.own_gap > 0 else "below"
        what = "Real revenue" if a.type == "Revenue" else "Real spending"
        planned = plan.get((a.department, a.account), np.nan)
        out.append(_finding("Past forecasts", "bias", f"{what} keeps landing {side} the forecast",
                            f"{a.department} / {a.account}", "History sheet", planned * a.own_gap,
                            f"{side.capitalize()} forecast by {abs(a.own_gap):.0%} on average over {a.months} "
                            f"months ({a.same_side} of {a.months} on that side), after taking out what moved "
                            f"the whole company. Next year's plan for this account is ${abs(planned):,.0f}."))
    return out


# ---------- check 3: assumptions ----------

def compare_assumptions(assumptions, public, budget):
    """Every plan assumption next to its public figure: one dict per assumption, matching or not."""
    rows = []
    lines = budget.drop_duplicates(LINE)
    both = assumptions.merge(public[["assumption", "public_value"]], on="assumption", how="left")
    if "unit" in public.columns:  # an assumption without a unit takes the unit of its public figure
        public_unit = dict(zip(public.assumption, public.unit))
        both["unit"] = [u if str(u).strip() not in ("", "nan", "None") else public_unit.get(name, "")
                        for u, name in zip(both.unit, both.assumption)]
    for a in both.itertuples():
        if pd.isna(a.public_value):
            continue
        if a.unit == "ILS per USD":
            differs = abs(a.plan_value / a.public_value - 1) > FX_TOLERANCE
        else:
            differs = abs(a.plan_value - a.public_value) > RATE_TOLERANCE_POINTS
        amount, note = None, f"Plan {a.plan_value:g}, public figure {a.public_value:g} ({a.unit})."
        if differs and a.unit == "ILS per USD":
            # Amounts paid in shekels were turned into dollars at the plan rate; redo them at the public rate.
            change = a.plan_value / a.public_value - 1
            shekel = lines[lines.paid_in == "ILS"]
            cost = shekel[shekel.type == "Cost"].amount.sum() * change
            revenue = shekel[shekel.type == "Revenue"].amount.sum() * change
            amount = revenue - cost
            note += (f" At the public rate, costs paid in shekels change by {_signed(cost)} and revenue earned "
                     f"in shekels by {_signed(revenue)}: operating profit changes by {_signed(revenue - cost)}.")
        elif differs and a.assumption == "Wage growth":
            salaries = lines[lines.account == "Salaries"].amount.sum()
            amount = salaries * ((1 + a.public_value / 100) / (1 + a.plan_value / 100) - 1)
            note += f" Planned salaries are ${salaries:,.0f}; at the public rate they cost {_signed(amount)}."
        rows.append({"assumption": a.assumption, "plan_value": a.plan_value, "public_value": a.public_value,
                     "unit": a.unit, "differs": bool(differs), "amount": amount, "note": note})
    return rows


def check_assumptions(assumptions, public, budget):
    return [_finding("Assumptions", "assumption", "Plan differs from the public figure", row["assumption"],
                     "Assumptions sheet", row["amount"], row["note"])
            for row in compare_assumptions(assumptions, public, budget) if row["differs"]]


# ---------- all together ----------

COLUMNS = ["check", "kind", "problem", "key", "where", "amount_usd", "note"]


def as_table(findings):
    return pd.DataFrame(findings, columns=COLUMNS)


def run_all(plan_path, history_path, public_path):
    budget, subtotals, assumptions = load_plan(plan_path)
    history = load_history(history_path)
    public = pd.read_csv(public_path)
    findings = check_file(budget, subtotals) + check_history(history, budget) \
        + check_assumptions(assumptions, public, budget)
    return as_table(findings), {"budget_lines": len(budget), "history_lines": len(history)}
