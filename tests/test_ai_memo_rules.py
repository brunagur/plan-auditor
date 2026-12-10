"""The rules that keep the AI honest: a draft with an invented number or an unsourced paragraph is rejected."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ai_memo  # noqa: E402

FACTS = {
    "F1": ("Logistics / Freight ran above forecast by 8% on average over 24 months. Next year's plan for this "
           "account is $8,012,600; if the pattern continues it is off by $634K.", "History sheet · Logistics / Freight"),
    "F2": ("The plan uses 3.45 shekels per dollar; the Bank of Israel rate is 3.285.", "Assumptions sheet · Bank of Israel"),
}


def test_a_faithful_draft_passes_and_keeps_its_sources():
    text = ("Freight ran 8% above forecast for 24 months, so its $8,012,600 plan may be $634K too low. [F1]\n"
            "The exchange rate of 3.45 is above the Bank of Israel figure of 3.285. [F2]")
    paragraphs, problems = ai_memo.check_draft(text, FACTS)
    assert problems == []
    assert len(paragraphs) == 2
    assert paragraphs[0][1] == ["History sheet · Logistics / Freight"]


def test_an_invented_number_is_rejected():
    text = "Freight ran 9% above forecast, so its plan may be $700K too low. [F1]"
    _paragraphs, problems = ai_memo.check_draft(text, FACTS)
    assert problems, "a draft with numbers that are not in the facts went through"


def test_a_short_amount_may_be_written_in_full():
    text = "If the pattern continues, Freight is off by $634,000. [F1]"
    _paragraphs, problems = ai_memo.check_draft(text, FACTS)
    assert problems == []


def test_a_paragraph_without_a_source_is_rejected():
    text = "The exchange rate of 3.45 is above the Bank of Israel figure of 3.285."
    _paragraphs, problems = ai_memo.check_draft(text, FACTS)
    assert problems
