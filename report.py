"""What the screens show, built from the findings.

No AI is called anywhere in this file: the numbers come from checks.py and the memo is assembled
from them by fixed sentences, so running the app costs nothing.
"""
import html
import json
import re
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import checks

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
EXAMPLE_LABEL = "Demo Foods Ltd · FY2027 budget"

CHECKS = ["File errors", "Past forecasts", "Assumptions"]
COLOR = {"File errors": "#2563EB", "Past forecasts": "#F59E0B", "Assumptions": "#8B5CF6"}
ACTION = {"File errors": "Fix the file", "Past forecasts": "Ask the department", "Assumptions": "Confirm the figure"}
COLOR_ON_NAVY = {"File errors": "#60A5FA", "Past forecasts": "#FBBF24", "Assumptions": "#C4B5FD"}
# The dark panels are graphite (slate); the names keep "navy" from the first version.
NAVY, NAVY_CARD, ON_NAVY_SOFT, ON_NAVY_MUTED = "#1E293B", "#2B3749", "#DCE3EC", "#A7B3C4"
MUTED, RULE = "#5B6472", "#DDE3EA"
CARD_SHADOW = "0 1px 2px rgba(15,23,42,.06), 0 10px 28px -16px rgba(15,23,42,.25)"


def dark():
    """True when the app runs with the dark theme (theme.base in the config or on the command line)."""
    try:
        return st.get_option("theme.base") == "dark"
    except Exception:
        return False


def palette():
    """Colours of the hand-made cards, for the light and the dark theme."""
    if dark():
        return {"card": "#162032", "rule": "#2A3649", "muted": "#9AA6B8", "ink": "#E5E7EB",
                "shadow": "0 1px 2px rgba(0,0,0,.4), 0 10px 28px -16px rgba(0,0,0,.7)"}
    return {"card": "#FFFFFF", "rule": RULE, "muted": MUTED, "ink": "#374151", "shadow": CARD_SHADOW}



# ---------- small helpers ----------

def money(value):
    """$4.2M, $180K, $640."""
    if value is None or pd.isna(value):
        return "n/a"
    value = abs(float(value))
    if value >= 999_500:
        return f"${value / 1e6:.1f}M"
    if value >= 1_000:
        return f"${value / 1e3:.0f}K"
    return f"${value:,.0f}"


def md(text):
    """Make text safe to place inside Markdown: a dollar sign would start a formula, and so on."""
    return re.sub(r"([\\`*_\[\]$#~|<>])", r"\\\1", str(text))


def e(text):
    return html.escape(str(text))


def plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


# ---------- reading files ----------

def read_upload(files, overrides=None, plan_year=None):
    """Read a visitor's files, whatever their layout. Nothing is written to disk.

    files      the uploaded files (one or several workbooks or CSVs)
    overrides  a reading plan corrected on screen, or None to guess
    Returns (tables, plan, sheets): tables = (budget, subtotals, assumptions, history, public, notes).
    """
    import reader
    sheets = {}
    for file in files:
        try:
            book = reader.read_workbook(file)
        except Exception as error:
            raise ValueError(f"'{getattr(file, 'name', 'The file')}' could not be opened as an Excel or CSV file.") from error
        for name, table in book.items():
            key = name if name not in sheets else f"{name} ({getattr(file, 'name', '')})"
            sheets[key] = table
    if not sheets:
        raise ValueError("The files have no sheet with data in it.")
    plan = overrides or reader.plan_reading(sheets)
    return reader.build_tables(sheets, plan, plan_year), plan, sheets


def fill_public_figures(tables):
    """When the visitor gave assumptions but no public figures, use the saved ones, refreshed from the
    Bank of Israel if it answers. Returns the tables with the public table and the notes adjusted."""
    budget, subtotals, assumptions, history, public, notes = tables
    if public is not None or not len(assumptions):
        return tables
    import public_figures
    public = public_figures.current_table(live=True)
    notes = [n for n in notes if not n.startswith("No public figures were given")]
    if public.live.any():
        notes.append("No public figures were given, so the saved ones were used; the exchange rate and the "
                     "interest rate were fetched from the Bank of Israel just now.")
    else:
        notes.append("No public figures were given, so the saved ones were used (the Bank of Israel service "
                     "did not answer, so they carry their saved dates).")
    return budget, subtotals, assumptions, history, public, notes


# ---------- the review ----------

def build_review(label, budget_raw, subtotals_raw, assumptions, history, public, example, notes=()):
    """Run the three checks and keep everything the review screen needs."""
    budget, subtotals = checks.prepare(budget_raw, subtotals_raw)
    if len(history):
        accounts, company = checks.judge_history(history)
        found = checks.check_file(budget, subtotals) + checks.check_history(history, budget)
    else:
        accounts = pd.DataFrame(columns=["department", "account", "type", "months", "own_gap", "same_side", "flagged"])
        company = pd.Series(dtype=float)
        found = checks.check_file(budget, subtotals)
    compared = []
    if public is not None and len(assumptions):
        compared = checks.compare_assumptions(assumptions, public, budget)
        found += checks.check_assumptions(assumptions, public, budget)
    findings = checks.as_table(found).sort_values("amount_usd", ascending=False, na_position="last")
    sources, details = {}, {}
    if public is not None and "source" in public.columns:
        sources = dict(zip(public.assumption, public.source))
        if {"as_of", "link"} <= set(public.columns):
            live = public["live"] if "live" in public.columns else pd.Series(False, index=public.index)
            details = {r.assumption: (f"{r.source} · fetched today" if is_live else r.source, r.as_of, r.link)
                       for r, is_live in zip(public.fillna("").itertuples(), live)}
    return {
        "label": label, "example": example,
        "findings": findings.reset_index(drop=True),
        "accounts": accounts, "company_gap": float(company.mean()) if len(company) else 0.0,
        "assumptions": compared, "assumptions_checked": public is not None and len(assumptions) > 0,
        "public_sources": sources, "public_details": details, "notes": list(notes),
        "budget_lines": len(budget), "history_months": int(history.month.nunique()) if len(history) else 0,
        "plan_vs_spent": plan_vs_spent(budget, history),
        "tables": {"budget": budget_raw, "subtotals": subtotals_raw, "assumptions": assumptions},
    }


def _span_label(months):
    """'2026' when the months are one calendar year, otherwise 'Feb 2026 – Jan 2027'."""
    first, last = pd.Timestamp(months[0] + "-01"), pd.Timestamp(months[-1] + "-01")
    if first.month == 1 and last.month == 12 and first.year == last.year:
        return str(first.year)
    return f"{first:%b %Y} – {last:%b %Y}"


def plan_vs_spent(budget, history):
    """What the plan asks for next to what was really spent, per account.

    Returns {"table": DataFrame indexed by (department, account) with plan, last, prior, pct_vs_last;
             "plan_label", "last_label", "prior_label"} or None without 12 months of history.
    """
    months = sorted(history.month.unique()) if len(history) else []
    if len(months) < 12:
        return None
    plan = budget.drop_duplicates(checks.LINE).groupby(["department", "account"]).amount.sum().rename("plan")
    last_months, prior_months = months[-12:], months[-24:-12]
    last = history[history.month.isin(last_months)].groupby(["department", "account"]).actual_usd.sum().rename("last")
    table = pd.concat([plan, last], axis=1, join="inner")
    table = table[table["last"].abs() > 0]
    if prior_months and len(prior_months) == 12:
        prior = history[history.month.isin(prior_months)].groupby(["department", "account"]).actual_usd.sum()
        table["prior"] = prior.reindex(table.index)
    else:
        table["prior"] = float("nan")
    table["pct_vs_last"] = table["plan"] / table["last"] - 1
    plan_years = sorted(budget.month.str[:4].unique())

    def by_department(kind):
        """Plan, last 12 months and the 12 before, summed by department, for costs or for revenue."""
        lines = budget.drop_duplicates(checks.LINE)
        plan_part = lines[lines.type == kind].groupby("department").amount.sum().rename("plan")
        past = history[history.type == kind]
        last_part = past[past.month.isin(last_months)].groupby("department").actual_usd.sum().rename("last")
        out = pd.concat([plan_part, last_part], axis=1, join="inner")
        out = out[out["last"].abs() > 0]
        out["prior"] = (past[past.month.isin(prior_months)].groupby("department").actual_usd.sum().reindex(out.index)
                        if len(prior_months) == 12 else float("nan"))
        out["pct_vs_last"] = out["plan"] / out["last"] - 1
        return out.sort_values("plan", ascending=False)

    costs, revenue = by_department("Cost"), by_department("Revenue")
    return {
        "table": table,
        "costs_by_department": costs,
        "revenue": None if revenue.empty else {"plan": float(revenue.plan.sum()), "last": float(revenue["last"].sum()),
                                               "pct_vs_last": float(revenue.plan.sum() / revenue["last"].sum() - 1)},
        "plan_label": f"Plan {plan_years[-1]}" if len(plan_years) == 1 else f"Plan {plan_years[0]}–{plan_years[-1]}",
        "last_label": f"Spent {_span_label(last_months)}",
        "prior_label": f"Spent {_span_label(prior_months)}" if len(prior_months) == 12 else None,
    }


@st.cache_data(show_spinner="Checking every line of the example…")
def example_review():
    budget, subtotals, assumptions = (pd.read_excel(DATA / "budget_fy2027.xlsx", sheet_name=sheet)
                                      for sheet in ("Budget", "Subtotals", "Assumptions"))
    history = pd.read_excel(DATA / "history_36m.xlsx", sheet_name="History")
    public = pd.read_csv(DATA / "public_figures.csv")
    return build_review(EXAMPLE_LABEL, budget, subtotals, assumptions, history, public, example=True)


@st.cache_data
def proof():
    """The fair test's main result, written by evaluate.py. None if the test has not been run."""
    path = HERE / "evaluation" / "test_summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def totals(review):
    by_check = review["findings"].groupby("check").amount_usd.sum()
    counts = review["findings"].groupby("check").size()
    return ({c: float(by_check.get(c, 0.0)) for c in CHECKS}, {c: int(counts.get(c, 0)) for c in CHECKS})


def describe(finding, review):
    """A finding as a short title and one line of detail."""
    if finding.kind == "bias":
        department, account = finding.key.split(" / ", 1)
        a = review["accounts"]
        a = a[(a.department == department) & (a.account == account)].iloc[0]
        side = "Over" if a.own_gap > 0 else "Under"
        detail = f"{side} forecast {a.same_side} of {a.months} months, {abs(a.own_gap):.0%} on average"
        detail += plan_vs_spent_phrase(review, department, account)
        return f"{department} · {account}", detail
    if finding.kind == "assumption":
        row = next(r for r in review["assumptions"] if r["assumption"] == finding.key)
        unit = "%" if "%" in str(row.get("unit", "")) else ""
        detail = f"Plan {row['plan_value']:g}{unit}, public figure {row['public_value']:g}{unit}"
        if row.get("amount") is not None and row["amount"] == row["amount"]:
            what = "operating profit" if row["unit"] == "ILS per USD" else "payroll"
            sign = "−" if row["amount"] < 0 else "+"
            detail += f" · {what} {sign}{money(abs(row['amount']))} at the public figure"
        return finding.key, detail
    return finding.problem, f"{finding.key} · {finding.where}"


def plan_vs_spent_phrase(review, department, account):
    """' · plan 2027 asks 11% less than was spent in 2026', or '' when there is no history to compare."""
    pvs = review.get("plan_vs_spent")
    if not pvs or (department, account) not in pvs["table"].index:
        return ""
    row = pvs["table"].loc[(department, account)]
    more_or_less = "more" if row.pct_vs_last >= 0 else "less"
    spent_in = pvs["last_label"].lower().replace("spent ", "spent in ")
    return f" · plan asks {abs(row.pct_vs_last):.0%} {more_or_less} than {spent_in}"


def tile_notes(review):
    _amounts, counts = totals(review)
    flagged = int(review["accounts"].flagged.sum()) if len(review["accounts"]) else 0
    if review["assumptions_checked"]:
        off = sum(r["differs"] for r in review["assumptions"])
        assumptions = f"{off} of {len(review['assumptions'])} don't match public data"
    else:
        assumptions = "Not checked: no public figures given"
    return {
        "File errors": f"{counts['File errors']} found",
        "Past forecasts": (f"{plural(flagged, 'account keeps', 'accounts keep')} missing the same way"),
        "Assumptions": assumptions,
    }


def memo(review):
    """The draft memo: the largest finding of each check, as (sentence, sources). Assembled by code."""
    paragraphs = []
    findings = review["findings"]
    amounts, counts = totals(review)
    total = sum(amounts.values())
    parts = [f"{money(amounts[c])} from {c.lower()}" for c in ("File errors", "Past forecasts", "Assumptions")
             if counts[c]]
    if parts:
        paragraphs.append((f"A total of {money(total)} in this plan needs a second look before approval: "
                           + ", ".join(parts) + ". The largest item of each check follows.", ["Plan Auditor summary"]))
    # The checks in the order of the money they put in question, largest first.
    for check in sorted(("Past forecasts", "Assumptions", "File errors"), key=lambda c: -amounts[c]):
        group = findings[findings.check == check]
        if group.empty:
            continue
        top = group.iloc[0].to_dict()  # a plain dict: on a Series, ".where" is a method, not the column
        if check == "Past forecasts":
            text = (f"{top['key']}: {top['note']} If the pattern continues, the plan for this account is off by "
                    f"{money(top['amount_usd'])}.")
            sources = [f"History sheet · {top['key']}"]
        elif check == "Assumptions":
            text = f"{top['key']}: {top['note']}"
            source = review["public_sources"].get(top["key"])
            sources = ["Assumptions sheet"] + ([source] if source else [])
        else:
            text = (f"{top['problem']}: {top['key']}. {top['note']} That is {money(top['amount_usd'])} in "
                    f"question. In all, the file has {plural(counts[check], 'problem', 'problems')} of this "
                    f"kind, worth {money(amounts[check])}.")
            sources = [top["where"]]
        paragraphs.append((text, sources))
    if parts:
        paragraphs.append(("Recommendation: hold approval until the file errors are corrected, the departments "
                           "explain the accounts that keep missing their forecast, and the assumptions that differ "
                           "from the public figures are confirmed or updated.", ["Plan Auditor summary"]))
    return paragraphs


@st.cache_data
def example_ai_memo():
    """The AI memo for the example, written once by make_example_memo.py. None if it was never made."""
    from ai_memo import load
    return load(DATA / "example_memo.json")


# ---------- the two custom blocks (no native element shows a headline number over a split bar) ----------

def _tile(check, amount, note, number):
    return (f'<div style="background:{NAVY_CARD};border:1px solid rgba(255,255,255,.10);border-radius:12px;'
            f'padding:20px 22px;display:flex;flex-direction:column;gap:6px">'
            f'<div style="display:flex;align-items:center;gap:8px;font-size:13px;font-weight:600;color:{ON_NAVY_MUTED}">'
            f'<span style="width:10px;height:10px;border-radius:3px;background:{COLOR_ON_NAVY[check]}"></span>'
            f'{number} · {e(check)}</div>'
            f'<div style="font-size:36px;font-weight:600;letter-spacing:-.02em;line-height:1.15">{e(amount)}</div>'
            f'<div style="color:{ON_NAVY_SOFT}">{e(note)}</div></div>')


def _split_bar(amounts):
    parts = [(c, amounts[c]) for c in CHECKS if amounts[c] > 0]
    label = "Split of the total: " + ", ".join(f"{c} {money(v)}" for c, v in parts)
    bars = "".join(f'<div style="flex:{v:.0f};background:{COLOR_ON_NAVY[c]}"></div>' for c, v in parts)
    return (f'<div role="img" aria-label="{e(label)}" style="display:flex;gap:2px;height:8px;border-radius:999px;'
            f'overflow:hidden">{bars}</div>')


def hero_html(review):
    amounts, _counts = totals(review)
    notes = tile_notes(review)
    tiles = "".join(_tile(c, money(amounts[c]) if amounts[c] else "$0", notes[c], i)
                    for i, c in enumerate(CHECKS, start=1))
    tag = "Example data · invented company" if review["example"] else "Your files · checked in memory, not stored"
    return f'''
<div style="background:{NAVY};color:#FFFFFF;border-radius:16px;padding:8px 32px 36px">
  <div style="display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;padding:16px 0;
              border-bottom:1px solid rgba(255,255,255,.12)">
    <span style="font-weight:700;font-size:18px;letter-spacing:-.01em">Plan Auditor</span>
    <span style="color:{ON_NAVY_MUTED};font-size:14px">{e(review["label"])}</span>
    <span style="font-size:12px;font-weight:600;color:#FCD9A5;border:1px solid rgba(252,217,165,.5);
                 padding:3px 10px;border-radius:999px">{e(tag)}</span>
  </div>
  <div style="padding:36px 0 28px;display:flex;flex-direction:column;gap:10px">
    <div style="font-size:13px;font-weight:600;color:{ON_NAVY_MUTED};letter-spacing:.08em;
                text-transform:uppercase">Review before approval</div>
    <div role="heading" aria-level="1" style="display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 20px;
                font-weight:600;line-height:1.05">
      <span style="font-size:clamp(52px,14vw,84px);letter-spacing:-.03em">{e(money(sum(amounts.values())))}</span>
      <span style="font-size:clamp(22px,6vw,30px);font-weight:500;color:{ON_NAVY_SOFT};letter-spacing:-.01em">of this
        plan needs a second look</span>
    </div>
    <div style="color:{ON_NAVY_MUTED};font-size:16px;max-width:760px">{review["budget_lines"]:,} lines ·
      {review["history_months"]} months of history · 3 checks · every number from a formula</div>
  </div>
  {_split_bar(amounts)}
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:16px;
              margin-top:28px">{tiles}</div>
</div>'''


def top_html(review, count=5):
    sized = review["findings"].dropna(subset=["amount_usd"]).head(count)
    if sized.empty:
        return ""
    largest = sized.amount_usd.max()
    p = palette()
    rows = []
    for n, f in enumerate(sized.itertuples(), start=1):
        title, detail = describe(f, review)
        color = COLOR[f.check]
        rows.append(
            f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px;padding:14px 0;'
            f'border-top:1px solid {p["rule"]}">'
            f'<span style="width:18px;font-weight:600;color:{p["muted"]}">{n}</span>'
            f'<div style="flex:1 1 300px;min-width:0"><div style="font-weight:600">{e(title)}</div>'
            f'<div style="color:{p["muted"]};font-size:14px">{e(detail)}</div></div>'
            f'<span style="display:flex;align-items:center;gap:6px;width:124px;font-size:13px;color:{p["ink"]}">'
            f'<span style="width:8px;height:8px;border-radius:2px;background:{color}"></span>{e(f.check)}</span>'
            f'<span style="width:148px;font-size:12px;font-weight:600;color:{color}"><span style="background:{color}1A;'
            f'padding:3px 10px;border-radius:999px">{e(ACTION[f.check])}</span></span>'
            f'<div style="flex:1 1 200px;display:flex"><div style="height:8px;border-radius:0 4px 4px 0;'
            f'background:{color};width:{max(2, 100 * f.amount_usd / largest):.0f}%"></div></div>'
            f'<span style="width:64px;text-align:right;font-weight:600;font-size:17px;'
            f'font-variant-numeric:tabular-nums">{e(money(f.amount_usd))}</span></div>')
    return (f'<div style="border:1px solid {p["rule"]};border-radius:12px;padding:24px 28px 10px;'
            f'background:{p["card"]};box-shadow:{p["shadow"]}">'
            f'<div style="display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;'
            f'gap:4px 16px;margin-bottom:12px"><span role="heading" aria-level="2" style="font-size:19px;'
            f'font-weight:600;letter-spacing:-.01em">Where to look first</span>'
            f'<span style="color:{p["muted"]};font-size:14px">Top {len(sized)} by money</span></div>'
            + "".join(rows) + '</div>')


def chart_key_html(entries):
    """A colour key whose squares are exactly the colours of the bars."""
    return (f'<div style="display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:{palette()["ink"]}">'
            + "".join(f'<span style="display:flex;align-items:center;gap:6px"><span style="width:10px;height:10px;'
                      f'border-radius:3px;background:{color}"></span>{e(label)}</span>' for color, label in entries)
            + '</div>')


def start_hero_html(review):
    amounts, _counts = totals(review)
    labels = {"File errors": "File errors", "Past forecasts": "Past forecasts that keep missing",
              "Assumptions": "Assumptions that don't match"}
    rows = "".join(
        f'<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 0;'
        f'border-top:1px solid rgba(255,255,255,.12)"><span style="display:flex;align-items:center;gap:8px;'
        f'color:{ON_NAVY_SOFT}"><span style="width:10px;height:10px;border-radius:3px;'
        f'background:{COLOR_ON_NAVY[c]}"></span>{labels[c]}</span>'
        f'<span style="font-weight:600;font-variant-numeric:tabular-nums">{e(money(amounts[c]))}</span></div>'
        for c in CHECKS)
    return f'''
<div style="background:{NAVY};color:#FFFFFF;border-radius:16px;padding:40px 36px;display:flex;flex-wrap:wrap;
            gap:32px 48px;align-items:center">
  <div style="flex:3 1 420px;min-width:0;display:flex;flex-direction:column;gap:16px">
    <div style="font-size:13px;font-weight:600;color:{ON_NAVY_MUTED};letter-spacing:.08em;
                text-transform:uppercase">Budget review for finance teams</div>
    <div role="heading" aria-level="1" style="font-size:clamp(30px,8vw,44px);font-weight:600;line-height:1.1;
                letter-spacing:-.02em">A second pair of eyes on your budget, before you approve it</div>
    <div style="color:{ON_NAVY_SOFT};font-size:18px;max-width:620px">Every line checked three ways.
      Where to look first, ranked by money. You decide.</div>
  </div>
  <div style="flex:2 1 300px;min-width:0;background:{NAVY_CARD};border:1px solid rgba(255,255,255,.10);
              border-radius:12px;padding:22px 24px">
    <div style="font-size:13px;font-weight:600;color:{ON_NAVY_MUTED}">What you get back · example</div>
    <div style="display:flex;align-items:baseline;gap:10px;margin:6px 0 12px">
      <span style="font-size:44px;font-weight:600;letter-spacing:-.02em">{e(money(sum(amounts.values())))}</span>
      <span style="color:{ON_NAVY_SOFT}">needs a second look</span>
    </div>
    {rows}
  </div>
</div>'''


# ---------- the dashboard pieces: KPI tiles, short cards, a ring and a ranking ----------

QUESTION = {"File errors": "Does the file add up?", "Past forecasts": "Who keeps missing the forecast?",
            "Assumptions": "Do the assumptions match public data?"}


def kpi(col, label, value, sub=None, delta=None, delta_color="off", help=None, icon=None, border=False):
    """A KPI tile: a real delta shows an arrow and a colour; a plain sub-line shows neither."""
    with col:
        if delta is not None:
            st.metric(label, value, delta, delta_color=delta_color, help=help, icon=icon, border=border)
        else:
            st.metric(label, value, sub, delta_color="off", delta_arrow="off", help=help, icon=icon, border=border)


def chip(text, color=None):
    p = palette()
    return (f'<span style="display:inline-block;padding:.1rem .55rem;border:1px solid {p["rule"]};border-radius:999px;'
            f'font-size:.8rem;color:{color or p["muted"]};white-space:nowrap">{e(text)}</span>')


def legend_html(keys=None):
    p = palette()
    keys = keys or CHECKS
    return '<div style="display:flex;gap:.9rem;flex-wrap:wrap;margin:.2rem 0 .4rem 0">' + "".join(
        f'<span style="font-size:.82rem;color:{p["muted"]}"><span style="display:inline-block;width:.7rem;height:.7rem;'
        f'border-radius:3px;background:{COLOR_ON_NAVY[k]};margin-right:.35rem;vertical-align:-1px"></span>{e(k)}</span>'
        for k in keys) + "</div>"


def split_bar_html(amounts, height=12):
    total = sum(v for v in amounts.values() if v > 0) or 1
    parts = "".join(f'<div title="{e(c)}: {money(amounts[c])} ({amounts[c] / total:.0%})" '
                    f'style="width:{100 * amounts[c] / total:.2f}%;background:{COLOR_ON_NAVY[c]}"></div>'
                    for c in CHECKS if amounts.get(c, 0) > 0)
    return (f'<div style="display:flex;height:{height}px;border-radius:6px;overflow:hidden;gap:2px;margin:.2rem 0 .6rem 0">'
            f'{parts}</div>')


def finding_row_html(f, review, rank=None):
    """A finding in two short lines: what and how much, then the check, the action and the why behind a click."""
    p = palette()
    color = COLOR_ON_NAVY[f.check] if dark() else COLOR[f.check]
    title, detail = describe(f, review)
    number = f'<span style="color:{p["muted"]};font-size:.9rem;margin-right:.5rem">#{rank}</span>' if rank else ""
    amount = money(f.amount_usd) if f.amount_usd == f.amount_usd else ""
    return (f'<div style="border-left:4px solid {color};padding:.55rem .9rem .5rem .9rem;margin:.3rem 0;background:{p["card"]};'
            f'border-radius:10px;box-shadow:{p["shadow"]}">'
            f'<div style="display:flex;justify-content:space-between;gap:1rem;align-items:baseline;flex-wrap:wrap">'
            f'<div style="font-size:1.05rem;font-weight:600;min-width:0">{number}{e(title)}'
            f'<span style="color:{p["muted"]};font-weight:400;font-size:.9rem"> &nbsp;{e(detail)}</span></div>'
            f'<div style="font-size:1.35rem;font-weight:700;white-space:nowrap">{e(amount)}</div></div>'
            f'<div style="display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;margin-top:.35rem;font-size:.9rem">'
            f'{chip(f.check, color)}<span style="color:{p["muted"]}">&#8594;</span><span>{e(ACTION[f.check])}</span></div>'
            f'<details style="margin-top:.3rem;font-size:.88rem;color:{p["muted"]}"><summary style="cursor:pointer">Why</summary>'
            f'<div style="padding:.3rem 0 0 .2rem;color:{p["ink"]}">{e(f.note)}</div></details></div>')


def styled(chart):
    p = palette()
    return (chart.configure(background="transparent", font="Inter").configure_view(strokeWidth=0)
            .configure_axis(labelColor=p["ink"], titleColor=p["muted"], gridColor=p["rule"], domainColor=p["rule"],
                            labelLimit=0, labelFontSize=12)
            .configure_legend(labelColor=p["ink"], titleColor=p["muted"], labelLimit=0))


def _colors():
    return COLOR_ON_NAVY if dark() else COLOR


def chart_donut(amounts):
    colors = _colors()
    p = palette()
    d = pd.DataFrame({"check": CHECKS, "usd": [amounts.get(c, 0.0) for c in CHECKS]})
    d = d[d.usd > 0]
    d["order"] = d.check.map({c: i for i, c in enumerate(CHECKS)})
    d["share"] = d.usd / d.usd.sum()
    ring = alt.Chart(d).mark_arc(innerRadius=62, outerRadius=92, cornerRadius=3, padAngle=0.02).encode(
        theta=alt.Theta("usd:Q", stack=True), order=alt.Order("order:Q"),
        color=alt.Color("check:N", scale=alt.Scale(domain=CHECKS, range=[colors[c] for c in CHECKS]), legend=None),
        tooltip=[alt.Tooltip("check:N", title="Check"), alt.Tooltip("usd:Q", title="In question, $", format=",.0f"),
                 alt.Tooltip("share:Q", title="Share", format=".0%")])
    centre = pd.DataFrame({"t": [money(d.usd.sum())], "s": ["in question"]})
    big = alt.Chart(centre).mark_text(fontSize=24, fontWeight="bold", color=p["ink"], dy=-6).encode(text="t:N")
    small = alt.Chart(centre).mark_text(fontSize=12, color=p["muted"], dy=14).encode(text="s:N")
    return styled((ring + big + small).properties(height=200, padding=0))


def chart_findings(review, count=8):
    """The largest findings as one bar each, coloured by the check that found them."""
    colors = _colors()
    p = palette()
    sized = review["findings"].dropna(subset=["amount_usd"]).head(count).copy()
    sized["title"] = [describe(f, review)[0] for f in sized.itertuples()]
    sized["label"] = [f"#{i}  {t}" for i, t in enumerate(sized.title, start=1)]
    sized["text"] = sized.amount_usd.map(money)
    sized["action"] = sized.check.map(ACTION)
    order = sized.label.tolist()
    bars = alt.Chart(sized).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("label:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)),
        x=alt.X("amount_usd:Q", title=None, axis=None),
        color=alt.Color("check:N", scale=alt.Scale(domain=CHECKS, range=[colors[c] for c in CHECKS]), legend=None),
        tooltip=[alt.Tooltip("title:N", title="Finding"), alt.Tooltip("problem:N", title="Problem"), alt.Tooltip("check:N", title="Check"),
                 alt.Tooltip("action:N", title="Action"), alt.Tooltip("amount_usd:Q", title="In question, $", format=",.0f")])
    text = alt.Chart(sized).mark_text(align="left", dx=6, color=p["ink"], fontSize=13, fontWeight="bold").encode(
        y=alt.Y("label:N", sort=order), x="amount_usd:Q", text="text:N")
    return styled((bars + text).properties(height=30 * len(sized) + 10)).configure_axis(
        domainOpacity=0, tickOpacity=0, labelLimit=0, labelColor=p["ink"], labelFontSize=13)


def hero_chips(title, subtitle, chips):
    p = palette()
    chips_html = "".join(f'<span style="display:inline-block;padding:.25rem .7rem;border:1px solid {p["rule"]};'
                         f'border-radius:999px;font-size:.85rem;color:{p["muted"]};margin:.15rem .3rem .15rem 0">{e(c)}</span>'
                         for c in chips)
    return (f'<div style="padding:.2rem 0 .6rem 0"><h1 style="margin:0 0 .3rem 0;font-size:2.2rem;line-height:1.15">{e(title)}</h1>'
            f'<p style="font-size:1.1rem;color:{p["muted"]};margin:0 0 .6rem 0;max-width:52rem">{e(subtitle)}</p>{chips_html}</div>')
