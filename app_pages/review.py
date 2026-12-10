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
if review["notes"]:
    with st.expander(f"How your files were read: {len(review['notes'])} notes", icon=":material/info:"):
        for note in review["notes"]:
            st.markdown(f"- {md(note)}")

DARK = report.dark()
NAVY, GRAY, REST = ("#E2E8F0", "#475569", "#475569") if DARK else (report.NAVY, "#C9CED6", "#C2C2C2")
INK = "#E5E7EB" if DARK else "#111827"  # text drawn inside the charts
BLUE, AMBER = report.COLOR["File errors"], report.COLOR["Past forecasts"]
pvs = review.get("plan_vs_spent")
if pvs is not None and len(pvs["costs_by_department"]):
    (chart_card,) = st.columns(1, border=True)  # a bordered column is a card (see the card style in streamlit_app.py)
    with chart_card:
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.subheader(f"{pvs['plan_label']} next to what was really spent", anchor=False)
            st.html(report.chart_key_html([(GRAY, pvs["last_label"]), (NAVY, pvs["plan_label"])]))
        depts = pvs["costs_by_department"].reset_index()
        rows = pd.concat([
            depts.assign(series=pvs["last_label"], amount=depts["last"]),
            depts.assign(series=pvs["plan_label"], amount=depts["plan"]),
        ])
        rows["text"] = rows.pct_vs_last.map(lambda v: f"{v:+.1%}")
        order = list(depts.department)
        tooltip = [alt.Tooltip("department:N", title="Department"),
                   alt.Tooltip("plan:Q", title=pvs["plan_label"], format="$,.0f"),
                   alt.Tooltip("last:Q", title=pvs["last_label"], format="$,.0f")]
        if pvs["prior_label"]:
            tooltip.append(alt.Tooltip("prior:Q", title=pvs["prior_label"], format="$,.0f"))
        base = alt.Chart(rows).encode(
            y=alt.Y("department:N", sort=order, title=None,
                    axis=alt.Axis(labelLimit=200, labelOverlap=False, labelFontSize=13),
                    scale=alt.Scale(paddingInner=0.35)),
            yOffset=alt.YOffset("series:N", sort=[pvs["last_label"], pvs["plan_label"]]),
            x=alt.X("amount:Q", title=None, axis=alt.Axis(format="$~s", tickCount=5),
                    scale=alt.Scale(padding=36)),
            tooltip=tooltip)
        bars = base.mark_bar(cornerRadius=2).encode(
            color=alt.Color("series:N", legend=None,
                            scale=alt.Scale(domain=[pvs["last_label"], pvs["plan_label"]], range=[GRAY, NAVY])))
        labels = (base.transform_filter(alt.datum.series == pvs["plan_label"])
                  .mark_text(align="left", dx=6, fontWeight="bold", fontSize=13, color=NAVY)
                  .encode(text="text:N"))
        st.altair_chart((bars + labels).configure(background="transparent", font="Inter"), height=46 * len(depts) + 40,
                        alt=f"Costs by department: {pvs['plan_label'].lower()} next to {pvs['last_label'].lower()}, "
                            "with the change in percent")
        total_pct = depts.plan.sum() / depts["last"].sum() - 1
        line = f"Costs {total_pct:+.0%} in total"
        if pvs["revenue"]:
            line += f" · revenue {pvs['revenue']['pct_vs_last']:+.0%}"
        st.caption(line + f". Costs only, {pvs['plan_label'].lower()} against {pvs['last_label'].lower()}.")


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
        st.caption(f"{len(errors)} found · {money(amounts['File errors'])}")
        by_problem = (errors.groupby("problem").agg(lines=("problem", "size"), amount=("amount_usd", "sum"))
                      .reset_index().sort_values(["amount", "lines"], ascending=False))
        by_problem["text"] = [
            (f"{money(r.amount)} · " if r.amount else "") + (f"{r.lines} lines" if r.lines > 1 else "1 line")
            for r in by_problem.itertuples()]
        base = alt.Chart(by_problem).encode(
            y=alt.Y("problem:N", sort=None, title=None, axis=alt.Axis(labelLimit=150, labelOverlap=False),
                    scale=alt.Scale(paddingInner=0.45)),
            x=alt.X("amount:Q", title=None, axis=None,
                    scale=alt.Scale(domain=[0, float(by_problem.amount.max()) * 2.4], nice=False)),
            tooltip=[alt.Tooltip("problem:N", title="Problem"), alt.Tooltip("lines:Q", title="Lines"),
                     alt.Tooltip("amount:Q", title="Money in question", format="$,.0f")])
        chart = (base.mark_bar(cornerRadius=3, color=BLUE)
                 + base.mark_text(align="left", dx=6, fontWeight="bold", color=INK).encode(text="text:N")
                 ).configure(background="transparent", font="Inter")
        st.altair_chart(chart, height=34 * len(by_problem) + 20,
                        alt="File errors by kind, with the money in question and the number of lines")
        st.caption("Rows and amounts: in the full list below and in the Excel export.")

with forecast_col:
    st.markdown(":orange-badge[Check 2]")
    st.subheader("Past forecasts", anchor=False)
    accounts = review["accounts"]
    zero_as_plain = "datum.value == 0 ? '0%' : format(datum.value, '+.0%')"
    y_axis = alt.Y("label:N", sort=None, title=None, axis=alt.Axis(labelLimit=240, labelOverlap=False),
                   scale=alt.Scale(paddingInner=0.45))

    def gap_chart(flagged_only=False):
        """Average gap between actual and forecast by account; flagged accounts in orange."""
        flagged = accounts[accounts.flagged]
        rest = accounts[~accounts.flagged]
        rest = rest.loc[rest.own_gap.abs().sort_values(ascending=False).index].head(
            0 if flagged_only and len(flagged) else max(3, 8 - len(flagged)))
        shown = pd.concat([flagged, rest]).sort_values("own_gap", ascending=False)
        shown["label"] = shown.department + " · " + shown.account
        shown["pattern"] = shown.flagged.map({True: "Keeps missing the same way", False: "No clear pattern"})
        chart = (
            alt.Chart(shown)
            .mark_bar(cornerRadius=3)
            .encode(
                x=alt.X("own_gap:Q", title=None, axis=alt.Axis(labelExpr=zero_as_plain, tickCount=5)),
                y=y_axis,
                color=alt.Color("pattern:N", legend=None,
                                scale=alt.Scale(domain=["Keeps missing the same way", "No clear pattern"],
                                                range=[AMBER, REST])),
                tooltip=[alt.Tooltip("label:N", title="Account"),
                         alt.Tooltip("own_gap:Q", title="Average gap", format="+.1%"),
                         alt.Tooltip("same_side:Q", title="Months on that side"),
                         alt.Tooltip("months:Q", title="Months of history")],
            )
        )
        st.html(report.chart_key_html([(AMBER, "Keeps missing the same way"), (REST, "No clear pattern")]))
        st.altair_chart(chart.configure(background="transparent", font="Inter"), height=30 * len(shown) + 50,
                        alt="Average gap between actual and forecast by account; the accounts that keep "
                            "missing the same way are highlighted")
        others = len(accounts) - len(shown)
        st.caption(
            (f"{others} other accounts show no clear pattern. " if others > 0 else "")
            + f"Company-wide, actuals ran {review['company_gap']:+.1%} against forecast; that part is not "
              f"held against any department.")

    pvs = review.get("plan_vs_spent")
    flagged_keys = list(accounts[accounts.flagged].set_index(["department", "account"]).index) if len(accounts) else []
    if accounts.empty:
        st.caption("Not enough history to judge: an account needs at least 12 months.")
    elif not flagged_keys:
        st.caption("No account keeps missing its forecast the same way. The largest average gaps:")
        gap_chart()
    else:
        if pvs and any(key in pvs["table"].index for key in flagged_keys):
            st.caption(f"{len(flagged_keys)} accounts keep missing their forecast. "
                       f"{pvs['plan_label']} against {pvs['last_label'].lower()}:")
            table = pvs["table"].loc[[k for k in flagged_keys if k in pvs["table"].index]].reset_index()
            table["label"] = table.department + " · " + table.account
            table["text"] = table.pct_vs_last.map(lambda v: f"{v:+.0%}")
            table["direction"] = (table.pct_vs_last >= 0).map({True: "Asks for more", False: "Asks for less"})
            table = table.sort_values("pct_vs_last", ascending=False)
            tooltip = [alt.Tooltip("label:N", title="Account"),
                       alt.Tooltip("plan:Q", title=pvs["plan_label"], format="$,.0f"),
                       alt.Tooltip("last:Q", title=pvs["last_label"], format="$,.0f")]
            if pvs["prior_label"]:
                tooltip.append(alt.Tooltip("prior:Q", title=pvs["prior_label"], format="$,.0f"))
            base = alt.Chart(table).encode(
                x=alt.X("pct_vs_last:Q", title=None, axis=alt.Axis(labelExpr=zero_as_plain, tickCount=5),
                        scale=alt.Scale(padding=28)),
                y=y_axis, tooltip=tooltip)
            bars = base.mark_bar(cornerRadius=3).encode(
                color=alt.Color("direction:N", legend=None,
                                scale=alt.Scale(domain=["Asks for more", "Asks for less"],
                                                range=[AMBER, BLUE])))
            labels = base.mark_text(fontWeight="bold", color=INK, dx=alt.expr("datum.pct_vs_last >= 0 ? 6 : -6"),
                                    align=alt.expr("datum.pct_vs_last >= 0 ? 'left' : 'right'")).encode(text="text:N")
            st.html(report.chart_key_html([(AMBER, f"Asks for more than {pvs['last_label'].lower()}"),
                                           (BLUE, f"Asks for less than {pvs['last_label'].lower()}")]))
            st.altair_chart((bars + labels).configure(background="transparent", font="Inter"), height=34 * len(table) + 50,
                            alt=f"{pvs['plan_label']} against {pvs['last_label'].lower()}, per flagged account, "
                                "in percent")
            with st.expander("Why these accounts: the gap against their own forecast"):
                gap_chart(flagged_only=True)
        else:
            st.caption("How far each account's actual landed from its forecast, on average, after taking out "
                       "what moved the whole company.")
            gap_chart()

with assumption_col:
    st.markdown(":violet-badge[Check 3]")
    st.subheader("Assumptions", anchor=False)
    if not review["assumptions_checked"]:
        st.caption("Not checked: no public figures file was given.")
    else:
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
                st.caption(f"[{md(detail[0])}]({detail[2]})", help=detail[1])

memo_col, proof_col = st.columns([3, 2], border=True)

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


with memo_col:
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

    def paragraph(text, sources):
        st.markdown(md(text) + "  \n" + " ".join(f":gray-badge[{md(source)}]" for source in sources))

    if paragraphs:
        paragraph(*paragraphs[0])
    if len(paragraphs) > 1:
        with st.expander(f"Read the full memo ({len(paragraphs)} paragraphs)", icon=":material/description:"):
            for text, sources in paragraphs[1:]:
                paragraph(text, sources)
            st.caption(footer + " You approve before anything is sent.")
    else:
        st.caption(footer)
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

with proof_col:
    result = report.proof()
    if result:
        st.subheader(f"Proof, measured on {result['files']} test files", anchor=False)
        st.metric("Planted problems caught",
                  f"{result['caught']:,} of {result['planted']:,} ({result['caught'] / result['planted']:.0%})")
        st.metric("False alarms", f"{result['false_alarms']} in {result['files']} files")
        st.caption("20 problems planted at random in each invented plan. Checks: under a second. "
                   "By hand: about two days (estimate).")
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
