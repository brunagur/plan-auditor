"""The fair test of the three checks.

Each test file is a new invented company plan with 20 problems planted in places and sizes drawn at
random, so no rule was written with those places in mind. The history is rebuilt at three levels of
forecast error (a regular account missing its monthly forecast by 5%, 7% or 10% on average), with and
without a company-wide movement on top.

Two separate sets of files:

  python evaluate.py --tuning   130 files used while the rules were being adjusted
  python evaluate.py            100 other files, run only after the rules were final.
                                These are the numbers to report.

The first 100 "final" files (seeds 1001 to 1100) showed a logic flaw the 30 tuning files had not:
in accounts with only 2 or 3 months, one flipped sign made the neighbouring lines look wrong too.
The flaw was fixed, those files joined the tuning set, and the final test moved to 100 new files.

Results are printed and saved in the folder "evaluation".
"""
import argparse
import json
import time
from pathlib import Path

import pandas as pd

from checks import as_table, check_assumptions, check_file, check_history, prepare
from make_test_data import OCCASIONAL, STEADY, UNEVEN, build_case, build_history, history_rng
from run_checks import score

TUNING_SEEDS = [*range(1, 31), *range(1001, 1101)]
TEST_SEEDS = range(2001, 2101)
MISS_LEVELS = [0.05, 0.07, 0.10]
HEADLINE = (0.07, True)  # the setting quoted as the main result: 7% typical miss, company-wide movement on
OUT = Path(__file__).resolve().parent / "evaluation"


def simple_rule(history):
    """The obvious rule, kept only for comparison: the actual on the same side of the forecast in
    10 of the last 12 months, and at least 4% away from it overall."""
    months = sorted(history.month.unique())[-12:]
    recent = history[history.month.isin(months) & (history.forecast_usd != 0)]
    out = []
    for (department, account), g in recent.groupby(["department", "account"], sort=False):
        above = int((g.actual_usd / g.forecast_usd > 1).sum())
        gap = g.actual_usd.sum() / g.forecast_usd.sum() - 1
        if max(above, len(g) - above) >= 10 and abs(gap) >= 0.04:
            out.append({"check": "Past forecasts", "kind": "bias", "key": f"{department} / {account}"})
    return as_table(out)


def account_class(key):
    account = key.split(" / ")[-1]
    if account in STEADY:
        return "steady (salaries, leases)"
    if account in UNEVEN or account in OCCASIONAL:
        return "hard to forecast"
    return "regular"


def evaluate(seeds):
    """Returns two tables: one row per planted problem, and one row per false alarm."""
    planted, alarms = [], []
    for seed in seeds:
        case = build_case(seed)
        budget, subtotals = prepare(case["budget"], case["subtotals"])
        key = case["key"]

        # File errors and assumptions do not depend on the history.
        fixed_key = key[key.check != "Past forecasts"]
        fixed = as_table(check_file(budget, subtotals)
                         + check_assumptions(case["assumptions"], case["public"], budget))
        caught, false = score(fixed, fixed_key)
        for r, c in zip(fixed_key.itertuples(), caught):
            planted.append({"seed": seed, "check": r.check, "kind": r.kind, "key": r.key, "caught": bool(c)})
        for r in false.itertuples():
            alarms.append({"seed": seed, "check": r.check, "kind": r.kind, "key": r.key, "problem": r.problem})

        bias_key = key[key.check == "Past forecasts"]
        for miss in MISS_LEVELS:
            for macro in (False, True):
                history = build_history(history_rng(seed), case["usual_by_month"], miss, macro, case["biases"])
                rules = {"statistical": as_table(check_history(history, budget)), "simple": simple_rule(history)}
                for rule, findings in rules.items():
                    caught, false = score(findings, bias_key)
                    setting = {"seed": seed, "check": "Past forecasts", "kind": "bias",
                               "typical_miss": miss, "macro": macro, "rule": rule}
                    for r, c in zip(bias_key.itertuples(), caught):
                        planted.append({**setting, "key": r.key, "planted_gap": r.planted_gap, "caught": bool(c)})
                    for r in false.itertuples():
                        alarms.append({**setting, "key": r.key, "problem": r.problem})
    columns = ["seed", "check", "kind", "key", "typical_miss", "macro", "rule", "planted_gap", "caught", "problem"]
    return (pd.DataFrame(planted).reindex(columns=columns[:-1]),
            pd.DataFrame(alarms).reindex(columns=columns[:8] + ["problem"]))


def rate(table):
    return f"{int(table.caught.sum()):,} of {len(table):,} ({table.caught.mean():.0%})"


def report(planted, alarms, files):
    print(f"Files tested: {files}. Each has 20 planted problems: 13 file errors, 5 biased forecasts, "
          f"2 assumptions.\n")

    file_p, file_a = planted[planted.check == "File errors"], alarms[alarms.check == "File errors"]
    print("1. FILE ERRORS")
    for kind, g in file_p.groupby("kind", sort=False):
        print(f"   {kind:<10} caught {rate(g):<22} false alarms: {int((file_a.kind == kind).sum())}")
    print(f"   {'all':<10} caught {rate(file_p):<22} false alarms: {len(file_a)} in {files} files\n")

    a_p, a_a = planted[planted.check == "Assumptions"], alarms[alarms.check == "Assumptions"]
    print("3. ASSUMPTIONS")
    print(f"   caught {rate(a_p)}, false alarms: {len(a_a)} in {files} files\n")

    print("2. PAST FORECASTS  (caught / false alarms in all files together)")
    bias_p, bias_a = planted[planted.check == "Past forecasts"], alarms[alarms.check == "Past forecasts"]
    print(f"   {'typical miss':<14}{'company-wide move':<19}{'statistical rule':<32}{'simple rule'}")
    for miss in MISS_LEVELS:
        for macro in (False, True):
            cells = []
            for rule in ("statistical", "simple"):
                p = bias_p[(bias_p.typical_miss == miss) & (bias_p.macro == macro) & (bias_p.rule == rule)]
                a = bias_a[(bias_a.typical_miss == miss) & (bias_a.macro == macro) & (bias_a.rule == rule)]
                cells.append(f"{rate(p)} / {len(a)}")
            print(f"   {miss:<14.0%}{'yes' if macro else 'no':<19}{cells[0]:<32}{cells[1]}")

    miss, macro = HEADLINE
    head_p = bias_p[(bias_p.typical_miss == miss) & (bias_p.macro == macro) & (bias_p.rule == "statistical")].copy()
    head_a = bias_a[(bias_a.typical_miss == miss) & (bias_a.macro == macro) & (bias_a.rule == "statistical")]
    head_p["size"] = pd.cut(head_p.planted_gap.abs(), [0.05, 0.08, 0.11, 0.15],
                            labels=["5% to 8%", "8% to 11%", "11% to 15%"], include_lowest=True)
    head_p["account"] = head_p.key.map(account_class)
    print(f"\n   Statistical rule at a {miss:.0%} typical miss with a company-wide move, by size of the planted gap:")
    for size, g in head_p.groupby("size", observed=True):
        print(f"      {size:<12} caught {rate(g)}")
    print("   ...and by type of account:")
    for name, g in head_p.groupby("account"):
        print(f"      {name:<26} caught {rate(g)}")

    total = len(file_p) + len(a_p) + len(head_p)
    caught = int(file_p.caught.sum() + a_p.caught.sum() + head_p.caught.sum())
    false = len(file_a) + len(a_a) + len(head_a)
    files_with_false = len(set(file_a.seed) | set(a_a.seed) | set(head_a.seed))
    print(f"\nMAIN RESULT ({miss:.0%} typical miss, company-wide move on)")
    print(f"   Planted problems caught: {caught:,} of {total:,} ({caught / total:.1%})")
    print(f"   False alarms: {false} in {files} files ({files_with_false} files had at least one)")
    by_miss = {f"{m:.0%}": rate(bias_p[(bias_p.typical_miss == m) & (bias_p.macro == macro)
                                       & (bias_p.rule == "statistical")]) for m in MISS_LEVELS}
    return {"files": files, "planted": total, "caught": caught, "false_alarms": false,
            "files_with_false_alarms": files_with_false, "typical_miss": miss,
            "by_check": {"File errors": {"caught": rate(file_p), "false_alarms": len(file_a)},
                         "Past forecasts": {"caught": rate(head_p), "false_alarms": len(head_a)},
                         "Assumptions": {"caught": rate(a_p), "false_alarms": len(a_a)}},
            "past_forecasts_by_typical_miss": by_miss}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tuning", action="store_true", help="use the files kept for adjusting the rules")
    args = parser.parse_args()
    name, seeds = ("tuning", TUNING_SEEDS) if args.tuning else ("test", TEST_SEEDS)

    start = time.perf_counter()
    planted, alarms = evaluate(seeds)
    summary = report(planted, alarms, len(seeds))
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    planted.to_csv(OUT / f"{name}_planted_problems.csv", index=False)
    alarms.to_csv(OUT / f"{name}_false_alarms.csv", index=False)
    print(f"\n{time.perf_counter() - start:.0f} seconds. Details saved in {OUT}")


if __name__ == "__main__":
    main()
