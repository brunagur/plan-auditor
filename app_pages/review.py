"""Review screen: what needs a second look, where to look first, and the detail behind each check."""
import altair as alt
import pandas as pd
import streamlit as st

import report
from report import md, money

START_PAGE = "app_pages/start.py"

uploaded = st.session_state.get("source") == "upload" and "upload_review" in st.session_state
review = st.session_state["upload_review"] if uploaded else report.example_review()
findings = review["findings"]
amounts, counts = report.totals(review)

st.html(report.hero_html(review))
top = report.top_html(review)
if top:
    st.html(top)
elif findings.empty:
    st.success("The three checks found nothing to flag in these files.", icon=":material/check_circle:")


def item(title, detail, amount=None):
    """One row of a card: what it is on the left, the money on the right."""
    with st.container(horizontal=True, wrap=False, vertical_alignment="top"):
        st.markdown(f"**{md(title)}**  \n:gray[{md(detail)}]", width="stretch")
        if amount is not None:
            st.markdown(f"**{md(amount)}**", width="content")


file_col, forecast_col, assumption_col = st.columns(3, border=True)

with file_col:
    st.markdown(":blue-badge[Check 1]")
    st.subheader("File errors", anchor=False)
    errors = findings[findings.check == "File errors"]
    if errors.empty:
        st.caption("No problem found inside the file.")
    else:
        st.caption(f"{len(errors)} found, worth {money(amounts['File errors'])}. The largest:")
        for f in errors.head(4).itertuples():
            item(f.problem, f"{f.key} · {f.where}", money(f.amount_usd))
        if len(errors) > 4:
            st.caption(f"{len(errors) - 4} more in the full list below.")

with forecast_col:
    st.markdown(":orange-badge[Check 2]")
    st.subheader("Past forecasts", anchor=False)
    accounts = review["accounts"]
    if accounts.empty:
        st.caption("Not enough history to judge: an account needs at least 12 months.")
    else:
        st.caption("How far each account's actual landed from its forecast, on average, after taking out "
                   "what moved the whole company.")
        flagged = accounts[accounts.flagged]
        rest = accounts[~accounts.flagged]
        rest = rest.loc[rest.own_gap.abs().sort_values(ascending=False).index].head(max(3, 8 - len(flagged)))
        shown = pd.concat([flagged, rest]).sort_values("own_gap", ascending=False)
        shown["label"] = shown.department + " · " + shown.account
        shown["pattern"] = shown.flagged.map({True: "Keeps missing the same way", False: "No clear pattern"})
        zero_as_plain = "datum.value == 0 ? '0%' : format(datum.value, '+.0%')"
        chart = (
            alt.Chart(shown)
            .mark_bar(cornerRadius=3)
            .encode(
                x=alt.X("own_gap:Q", title=None, axis=alt.Axis(labelExpr=zero_as_plain, tickCount=5)),
                y=alt.Y("label:N", sort=None, title=None,
                        axis=alt.Axis(labelLimit=240, labelOverlap=False),
                        scale=alt.Scale(paddingInner=0.45)),
                color=alt.Color("pattern:N", legend=None,
                                scale=alt.Scale(domain=["Keeps missing the same way", "No clear pattern"],
                                                range=["#F47230", "#C2C2C2"])),
                tooltip=[alt.Tooltip("label:N", title="Account"),
                         alt.Tooltip("own_gap:Q", title="Average gap", format="+.1%"),
                         alt.Tooltip("same_side:Q", title="Months on that side"),
                         alt.Tooltip("months:Q", title="Months of history")],
            )
        )
        st.html(report.chart_key_html([("#F47230", "Keeps missing the same way"), ("#C2C2C2", "No clear pattern")]))
        st.altair_chart(chart, height=30 * len(shown) + 50,
                        alt="Average gap between actual and forecast by account; the accounts that keep "
                            "missing the same way are highlighted")
        others = len(accounts) - len(shown)
        st.caption(
            (f"{others} other accounts show no clear pattern. " if others > 0 else "")
            + f"Company-wide, actuals ran {review['company_gap']:+.1%} against forecast; that part is not "
              f"held against any department.")

with assumption_col:
    st.markdown(":green-badge[Check 3]")
    st.subheader("Assumptions", anchor=False)
    if not review["assumptions_checked"]:
        st.caption("Not checked: no public figures file was given.")
    else:
        st.caption("The plan next to the latest published figures." if review["public_details"]
                   else "The plan next to the public figures you gave.")
        for row in review["assumptions"]:
            with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                st.markdown(f"**{md(row['assumption'])}**")
                st.markdown(":red-badge[:material/warning: Doesn't match]" if row["differs"]
                            else ":gray-badge[:material/check: Matches]", width="content")
            unit = "%" if str(row["unit"]).startswith("%") else ""
            line = f"Plan {row['plan_value']:g}{unit} → public {row['public_value']:g}{unit}"
            if not row["differs"]:
                line += " · no change" if row["plan_value"] == row["public_value"] else " · within range"
            elif row["amount"] is not None:
                sign = "+" if row["amount"] > 0 else "−"
                what = "operating profit" if row["unit"] == "ILS per USD" else "payroll"
                line += f" · {what} {sign}{money(row['amount'])}"
            st.caption(md(line))
            detail = review["public_details"].get(row["assumption"])
            if detail and detail[2]:
                st.caption(f"[{md(detail[0])} · {md(detail[1])}]({detail[2]})")

memo_col, proof_col = st.columns([3, 2])

CODE_FOOTER = "Draft assembled by code from the findings. Review and edit before sending."


def ai_footer(memo):
    return (f"Drafted by AI ({memo['model']}, {memo['date']}) from the findings. Code checked that every "
            f"number in it appears in the findings and that every paragraph has a source. "
            f"Review and edit before sending.")


def draft_with_ai(review):
    """Runs before the page reruns. The key is read once and cleared from the session straight away."""
    key = st.session_state.get("visitor_key", "")
    st.session_state["visitor_key"] = ""
    if not key:
        st.session_state["ai_draft_problem"] = "Paste an OpenAI API key first."
        return
    import ai_memo
    try:
        result = ai_memo.draft(review, key)
    except Exception as error:
        st.session_state["ai_draft_problem"] = (f"The request did not go through ({type(error).__name__}). "
                                                "Check the key and try again.")
        return
    finally:
        del key
    if result["problems"]:
        st.session_state["ai_draft_problem"] = ("The AI draft broke the rules, so it was not used: "
                                                + "; ".join(result["problems"]))
    else:
        st.session_state["upload_ai_memo"] = {**result, "label": review["label"]}


with memo_col.container(border=True, height="stretch"):
    st.subheader("Review memo", anchor=False)
    ai = report.example_ai_memo() if review["example"] else st.session_state.get("upload_ai_memo")
    if ai and ai.get("label") not in (None, review["label"]):
        ai = None
    paragraphs, footer = (ai["paragraphs"], ai_footer(ai)) if ai else (report.memo(review), CODE_FOOTER)
    if ai:
        st.markdown(":blue-badge[:material/auto_awesome: Drafted by AI] "
                    ":green-badge[:material/verified: Numbers checked by code]")
    if not paragraphs:
        st.caption("Nothing to report.")
    for text, sources in paragraphs:
        st.markdown(md(text) + "  \n" + " ".join(f":gray-badge[{md(source)}]" for source in sources))
    st.caption(footer + " You approve before anything is sent.")
    from excel_export import review_workbook
    from memo_docx import memo_docx
    with st.container(horizontal=True):
        st.download_button("Export memo (Word)", memo_docx(review, paragraphs, footer), "review_memo.docx",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                           icon=":material/download:", on_click="ignore", key="export_memo")
        st.download_button("Export review (Excel)", review_workbook(review), "plan_auditor_review.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/download:", on_click="ignore", key="export_excel",
                           help="The findings, plus the original sheets with every flagged row marked in yellow.")
    if not review["example"] and not ai and not findings.empty:
        with st.expander("Draft this memo with AI, using your own OpenAI key", icon=":material/auto_awesome:"):
            st.caption("Your key is used for this one request and then cleared; it is never stored. "
                       "The request costs about one cent.")
            with st.form("ai_draft", border=False):
                st.text_input("OpenAI API key", type="password", key="visitor_key")
                st.form_submit_button("Draft with AI", icon=":material/auto_awesome:", key="draft_ai",
                                      on_click=draft_with_ai, args=(review,))
            problem = st.session_state.pop("ai_draft_problem", None)
            if problem:
                st.error(problem)

with proof_col.container(border=True, height="stretch"):
    result = report.proof()
    if result:
        st.subheader(f"Proof, measured on {result['files']} test files", anchor=False)
        st.metric("Planted problems caught",
                  f"{result['caught']:,} of {result['planted']:,} ({result['caught'] / result['planted']:.0%})")
        st.metric("False alarms", f"{result['false_alarms']} in {result['files']} files")
        st.caption("Each file had 20 problems planted in places drawn at random. It is a simulation, not a "
                   "test on real books. The checks ran in under a second; a review by hand is estimated at about two days.")
    else:
        st.subheader("Proof", anchor=False)
        st.caption("The test has not been run yet.")

with st.expander(f"All {len(findings)} findings", icon=":material/list:"):
    table = findings.rename(columns={"check": "Check", "problem": "Problem", "key": "About", "where": "Where",
                                     "amount_usd": "Money in question (USD)", "note": "Numbers behind it"})
    st.dataframe(table.drop(columns="kind"), hide_index=True, alt="Every finding of the three checks",
                 column_config={"Money in question (USD)": st.column_config.NumberColumn(format="dollar")})
    st.caption("The Excel export above holds this list, plus the original sheets with every flagged row "
               "marked in yellow and the problem written next to it.")

if uploaded:
    if st.button("Show the example instead", icon=":material/swap_horiz:", key="back_to_example"):
        st.session_state["source"] = "example"
        st.rerun()
