"""Run the three checks on the example files and score them against the answer key.

Run:  python run_checks.py
"""
import time
from pathlib import Path

import pandas as pd

from checks import run_all

DATA = Path(__file__).resolve().parent / "data"


def score(findings, answer_key):
    """Compare findings with the answer key. A planted problem counts as caught only when a finding
    names the same place and the same type of problem."""
    found = set(zip(findings.kind, findings.key))
    planted = set(zip(answer_key.kind, answer_key.key))
    caught = pd.Series([pair in found for pair in zip(answer_key.kind, answer_key.key)],
                       index=answer_key.index, dtype=bool)
    false_alarm = pd.Series([pair not in planted for pair in zip(findings.kind, findings.key)],
                            index=findings.index, dtype=bool)
    return caught, findings[false_alarm]


def main():
    start = time.perf_counter()
    findings, sizes = run_all(DATA / "budget_fy2027.xlsx", DATA / "history_24m.xlsx",
                              DATA / "public_figures.csv")
    seconds = time.perf_counter() - start

    answer_key = pd.read_csv(DATA / "planted_problems.csv")
    caught, false_alarms = score(findings, answer_key)
    missed = answer_key[~caught]

    pd.set_option("display.width", 200, "display.max_colwidth", 60)
    print(f"Checked {sizes['budget_lines']:,} budget lines and {sizes['history_lines']:,} history lines "
          f"in {seconds:.1f} seconds.\n")
    print(findings.groupby("check", sort=False).agg(findings=("key", "count"), usd=("amount_usd", "sum"))
          .round(0).to_string())
    print(f"\nMoney in question: ${findings.amount_usd.sum():,.0f}")
    print(f"\nPlanted problems caught: {int(caught.sum())} of {len(answer_key)}")
    if len(missed):
        print("Missed:", ", ".join(f"{r.id} ({r.problem}: {r.key})" for r in missed.itertuples()))
    print(f"False alarms: {len(false_alarms)}")
    if len(false_alarms):
        print(false_alarms[["check", "problem", "key", "where"]].to_string(index=False))
    findings.to_csv(DATA / "findings.csv", index=False)
    print("\nFull list saved to", DATA / "findings.csv")


if __name__ == "__main__":
    main()
