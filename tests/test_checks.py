"""The three checks on an invented plan with known planted problems, and the review built from them."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import checks  # noqa: E402
import report  # noqa: E402
from make_test_data import build_case  # noqa: E402


@pytest.fixture(scope="module")
def case():
    return build_case(seed=4242)


@pytest.fixture(scope="module")
def review(case):
    return report.build_review("seed 4242", case["budget"], case["subtotals"], case["assumptions"],
                               case["history"], case["public"], example=False)


def test_file_errors_catch_nearly_every_planted_problem(case):
    budget, subtotals = checks.prepare(case["budget"], case["subtotals"])
    found = checks.as_table(checks.check_file(budget, subtotals))
    planted = case["key"][case["key"].check == "File errors"]
    hits = planted.apply(lambda r: ((found.kind == r.kind) & (found.key == r.key)).any(), axis=1)
    assert hits.mean() >= 0.9, f"caught {int(hits.sum())} of {len(planted)}"
    assert len(found) <= len(planted) + 2, "more than two unplanted findings"


def test_assumptions_check_matches_the_planted_ones(case):
    budget, _ = checks.prepare(case["budget"], case["subtotals"])
    found = checks.as_table(checks.check_assumptions(case["assumptions"], case["public"], budget))
    planted = set(case["key"][case["key"].check == "Assumptions"].key)
    assert set(found.key) == planted


def test_history_check_flags_only_biased_accounts(case):
    budget, _ = checks.prepare(case["budget"], case["subtotals"])
    found = checks.as_table(checks.check_history(case["history"], budget))
    planted = set(case["key"][case["key"].check == "Past forecasts"].key)
    assert len(set(found.key) & planted) >= 3, "fewer than three of the five biased accounts caught"
    assert len(set(found.key) - planted) <= 1, "more than one false alarm"


def test_findings_carry_money_and_are_sorted(review):
    findings = review["findings"]
    assert set(findings.check) <= {"File errors", "Past forecasts", "Assumptions"}
    sized = findings.amount_usd.dropna()
    assert (sized.diff().dropna() <= 0).all(), "findings are not sorted by money"
    assert (sized >= 0).all()


def test_review_has_what_the_screens_and_exports_need(review):
    for key in ("findings", "accounts", "company_gap", "assumptions", "plan_vs_spent", "tables", "notes"):
        assert key in review
    pvs = review["plan_vs_spent"]
    assert set(pvs["table"].columns) >= {"plan", "last", "pct_vs_last"}
    assert pvs["plan_label"].startswith("Plan") and pvs["last_label"].startswith("Spent")


def test_memo_numbers_come_from_the_findings(review):
    paragraphs = report.memo(review)
    assert paragraphs, "no memo paragraphs"
    for text, sources in paragraphs:
        assert sources, f"paragraph without a source: {text[:60]}"


def test_exports_produce_files(review):
    from excel_export import review_workbook
    from memo_docx import memo_docx
    paragraphs = report.memo(review)
    assert len(memo_docx(review, paragraphs, "footer")) > 10_000
    assert len(review_workbook(review)) > 10_000


def test_assumption_without_a_unit_takes_the_unit_of_the_public_figure():
    """A sheet with only a name and a value: the exchange rate is still compared as a rate, not as points."""
    assumptions = pd.DataFrame({"assumption": ["Shekels per dollar", "Wage growth"], "plan_value": [3.7, 5.0],
                                "unit": ["", ""]})
    public = pd.DataFrame({"assumption": ["Shekels per dollar", "Wage growth"], "public_value": [3.3, 4.9],
                           "unit": ["ILS per USD", "% per year"]})
    budget = pd.DataFrame({"department": ["A"], "cost_center": ["B"], "account": ["Rent"], "type": ["Cost"],
                           "paid_in": ["ILS"], "month": ["2027-01"], "amount_usd": [1000.0], "amount": [1000.0]})
    rows = {r["assumption"]: r for r in checks.compare_assumptions(assumptions, public, budget)}
    assert rows["Shekels per dollar"]["differs"] is True   # 12% apart: far beyond the 2% tolerance
    assert rows["Wage growth"]["differs"] is False         # a tenth of a point apart
