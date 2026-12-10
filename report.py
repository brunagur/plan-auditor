"""What the screens show, built from the findings.

No AI is called anywhere in this file: the numbers come from checks.py and the memo is assembled
from them by fixed sentences, so running the app costs nothing.
"""
import html
import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st

import checks

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
EXAMPLE_LABEL = "Demo Foods Ltd · FY2027 budget"

CHECKS = ["File errors", "Past forecasts", "Assumptions"]
COLOR = {"File errors": "#257DE0", "Past forecasts": "#F47230", "Assumptions": "#00B894"}
COLOR_ON_NAVY = {"File errors": "#338CED", "Past forecasts": "#E76624", "Assumptions": "#00A888"}
NAVY, NAVY_CARD, ON_NAVY_SOFT, ON_NAVY_MUTED = "#0B1B36", "#142A4E", "#DCE4F0", "#B8C4D9"
MUTED, RULE = "#5B6472", "#E5E7EB"

SHEETS = {
    "Budget": ["department", "cost_center", "account", "type", "paid_in", "month", "amount_usd"],
    "Subtotals": ["department", "month", "stated_total_costs_usd"],
    "Assumptions": ["assumption", "plan_value", "unit"],
}
HISTORY_COLUMNS = ["department", "account", "type", "month", "forecast_usd", "actual_usd"]
PUBLIC_COLUMNS = ["assumption", "public_value"]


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

def _months(column):
    """Months as text like 2027-03, whether the spreadsheet holds text or dates."""
    if pd.api.types.is_datetime64_any_dtype(column):
        return column.dt.strftime("%Y-%m")
    return column.astype(str).str.strip().str[:7]


def _need(table, columns, name):
    missing = [c for c in columns if c not in table.columns]
    if missing:
        raise ValueError(f"The {name} is missing the column{'s' if len(missing) > 1 else ''}: {', '.join(missing)}.")


def read_upload(budget_file, history_file, public_file=None):
    """Read a visitor's files into the same tables the example uses. Nothing is written to disk."""
    try:
        book = pd.read_excel(budget_file, sheet_name=None)
    except Exception as error:
        raise ValueError("The budget file could not be opened as an Excel workbook.") from error
    for sheet, columns in SHEETS.items():
        if sheet not in book:
            raise ValueError(f"The budget file has no sheet named '{sheet}'.")
        _need(book[sheet], columns, f"sheet '{sheet}'")
    try:
        history = pd.read_excel(history_file, sheet_name=0)
    except Exception as error:
        raise ValueError("The history file could not be opened as an Excel workbook.") from error
    _need(history, HISTORY_COLUMNS, "history file")
    public = None
    if public_file is not None:
        try:
            public = pd.read_csv(public_file)
        except Exception as error:
            raise ValueError("The public figures file could not be read as a CSV file.") from error
        _need(public, PUBLIC_COLUMNS, "public figures file")

    budget, subtotals = book["Budget"], book["Subtotals"]
    budget["month"], subtotals["month"], history["month"] = (
        _months(budget["month"]), _months(subtotals["month"]), _months(history["month"]))
    for column in ("forecast_usd", "actual_usd"):
        history[column] = pd.to_numeric(history[column], errors="coerce")
    history = history.dropna(subset=["forecast_usd", "actual_usd"])
    return budget, subtotals, book["Assumptions"], history, public


# ---------- the review ----------

def build_review(label, budget_raw, subtotals_raw, assumptions, history, public, example):
    """Run the three checks and keep everything the review screen needs."""
    budget, subtotals = checks.prepare(budget_raw, subtotals_raw)
    accounts, company = checks.judge_history(history)
    found = checks.check_file(budget, subtotals) + checks.check_history(history, budget)
    compared = []
    if public is not None:
        compared = checks.compare_assumptions(assumptions, public, budget)
        found += checks.check_assumptions(assumptions, public, budget)
    findings = checks.as_table(found).sort_values("amount_usd", ascending=False, na_position="last")
    sources, details = {}, {}
    if public is not None and "source" in public.columns:
        sources = dict(zip(public.assumption, public.source))
        if {"as_of", "link"} <= set(public.columns):
            details = {r.assumption: (r.source, r.as_of, r.link) for r in public.fillna("").itertuples()}
    return {
        "label": label, "example": example,
        "findings": findings.reset_index(drop=True),
        "accounts": accounts, "company_gap": float(company.mean()) if len(company) else 0.0,
        "assumptions": compared, "assumptions_checked": public is not None, "public_sources": sources, "public_details": details,
        "budget_lines": len(budget), "history_months": int(history.month.nunique()),
    }


@st.cache_data(show_spinner="Checking every line of the example…")
def example_review():
    budget, subtotals, assumptions = (pd.read_excel(DATA / "budget_fy2027.xlsx", sheet_name=sheet)
                                      for sheet in ("Budget", "Subtotals", "Assumptions"))
    history = pd.read_excel(DATA / "history_24m.xlsx", sheet_name="History")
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
        side = "Above" if a.own_gap > 0 else "Below"
        return (f"{department} · {account}",
                f"{side} forecast by {abs(a.own_gap):.0%} on average, {a.same_side} of {a.months} months")
    if finding.kind == "assumption":
        row = next(r for r in review["assumptions"] if r["assumption"] == finding.key)
        return finding.key, f"Plan {row['plan_value']:g}, public figure {row['public_value']:g}"
    return finding.problem, f"{finding.key} · {finding.where}"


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
    for check in ("Past forecasts", "Assumptions", "File errors"):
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
    return paragraphs


@st.cache_data
def example_ai_memo():
    """The AI memo for the example, written once by make_example_memo.py. None if it was never made."""
    from ai_memo import load
    return load(DATA / "example_memo.json")


def memo_as_text(review, paragraphs, footer):
    lines = [f"Review memo: {review['label']}", ""]
    for text, sources in paragraphs:
        lines += [text, "Source: " + "; ".join(sources), ""]
    lines.append(footer)
    return "\n".join(lines)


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
      <span style="font-size:84px;letter-spacing:-.03em">{e(money(sum(amounts.values())))}</span>
      <span style="font-size:30px;font-weight:500;color:{ON_NAVY_SOFT};letter-spacing:-.01em">of this plan
        needs a second look</span>
    </div>
    <div style="color:{ON_NAVY_MUTED};font-size:16px;max-width:760px">{review["budget_lines"]:,} budget lines and
      {review["history_months"]} months of history, checked three ways. Every number comes from a formula,
      and you make the decision.</div>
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
    rows = []
    for n, f in enumerate(sized.itertuples(), start=1):
        title, detail = describe(f, review)
        color = COLOR[f.check]
        rows.append(
            f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px;padding:14px 0;'
            f'border-top:1px solid {RULE}">'
            f'<span style="width:18px;font-weight:600;color:{MUTED}">{n}</span>'
            f'<div style="flex:1 1 300px;min-width:0"><div style="font-weight:600">{e(title)}</div>'
            f'<div style="color:{MUTED};font-size:14px">{e(detail)}</div></div>'
            f'<span style="display:flex;align-items:center;gap:6px;width:124px;font-size:13px;color:#374151">'
            f'<span style="width:8px;height:8px;border-radius:2px;background:{color}"></span>{e(f.check)}</span>'
            f'<div style="flex:1 1 200px;display:flex"><div style="height:8px;border-radius:0 4px 4px 0;'
            f'background:{color};width:{max(2, 100 * f.amount_usd / largest):.0f}%"></div></div>'
            f'<span style="width:64px;text-align:right;font-weight:600;font-size:17px;'
            f'font-variant-numeric:tabular-nums">{e(money(f.amount_usd))}</span></div>')
    return (f'<div style="border:1px solid {RULE};border-radius:12px;padding:24px 28px 10px">'
            f'<div style="display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;'
            f'gap:4px 16px;margin-bottom:12px"><span role="heading" aria-level="2" style="font-size:19px;'
            f'font-weight:600;letter-spacing:-.01em">Where to look first</span>'
            f'<span style="color:{MUTED};font-size:14px">Top {len(sized)} by money</span></div>'
            + "".join(rows) + '</div>')


def chart_key_html(entries):
    """A colour key whose squares are exactly the colours of the bars."""
    return ('<div style="display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:#374151">'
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
    <div role="heading" aria-level="1" style="font-size:44px;font-weight:600;line-height:1.1;
                letter-spacing:-.02em">A second pair of eyes on your budget, before you approve it</div>
    <div style="color:{ON_NAVY_SOFT};font-size:18px;max-width:620px">Plan Auditor reads every line of the plan,
      checks it three ways and shows you where to look first. You make the decision.</div>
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
