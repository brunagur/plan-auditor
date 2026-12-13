"""The upload flow on the start page, end to end: files in, 'Run the checks', a review in the session."""
import sys
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class FakeUpload:
    """What st.file_uploader hands back: a name, a size and the bytes."""

    def __init__(self, path):
        self.name = path.name
        self._data = path.read_bytes()
        self.size = len(self._data)

    def getvalue(self):
        return self._data


def _run_start_with(monkeypatch, files):
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: files)
    monkeypatch.setattr(st, "switch_page", lambda page: None)
    at = AppTest.from_file(str(ROOT / "app_pages" / "start.py"), default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="check_files").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_example_files_uploaded_give_a_full_review(monkeypatch):
    files = [FakeUpload(ROOT / "data" / name) for name in ("budget_fy2027.xlsx", "history_36m.xlsx", "public_figures.csv")]
    at = _run_start_with(monkeypatch, files)
    review = at.session_state["upload_review"]
    assert at.session_state["source"] == "upload"
    # Findings name the Excel cell of the line, through the cache and all.
    assert review["findings"]["where"].str.contains(r"Budget sheet, cell [A-Z]+\d+").any()
    assert review["budget_lines"] == 1730 and review["history_months"] == 36
    assert set(review["findings"].check) == {"File errors", "Past forecasts", "Assumptions"}


def test_budget_alone_still_gives_a_review_and_says_what_was_skipped(monkeypatch):
    at = _run_start_with(monkeypatch, [FakeUpload(ROOT / "data" / "budget_fy2027.xlsx")])
    review = at.session_state["upload_review"]
    # The budget workbook carries its assumptions, so that check runs against fetched or saved public figures.
    assert "File errors" in set(review["findings"].check)
    assert "Past forecasts" not in set(review["findings"].check)
    assert any("past forecasts check was skipped" in n for n in review["notes"])


def test_a_file_that_is_not_a_budget_shows_a_plain_error(monkeypatch, tmp_path):
    path = tmp_path / "notes.csv"
    path.write_text("Topic,Owner\nLunch,Dana\nParking,Noa\n", encoding="utf-8")
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: [FakeUpload(path)])
    monkeypatch.setattr(st, "switch_page", lambda page: None)
    at = AppTest.from_file(str(ROOT / "app_pages" / "start.py"), default_timeout=120).run()
    at.button(key="check_files").click().run()
    assert not at.exception
    assert "upload_review" not in at.session_state
    assert any("No sheet looks like a budget" in e.value for e in at.error)
