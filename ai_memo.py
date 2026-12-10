"""The review memo written by AI, under rules that code enforces.

The AI receives a numbered list of facts taken from the findings and writes the memo from them.
It does no math. Before a draft is accepted, code checks two things:

  1. every number in the text appears in one of the facts it was given;
  2. every paragraph names at least one fact, so each sentence can show its source.

A draft that breaks either rule is rejected, and the memo assembled by code is shown instead.

The API key is never stored: it is passed in for one call and dropped.
"""
import json
import re
from datetime import date

from report import money, totals

MODEL = "gpt-4.1"
MAX_FACTS = 8

INSTRUCTIONS = """You draft the review memo that a finance analyst sends to the CFO before a budget is approved.

Write from the numbered facts only. Rules:
- 3 to 5 short paragraphs, plain business English, no headings and no bullet points.
- Start with the total that needs a second look, then the items that matter most, then a recommendation.
- Use only numbers that appear in the facts, written exactly as they appear there. Do not add, subtract,
  round, convert or estimate anything. If a number is not in the facts, write the sentence without it.
- End every paragraph with the ids of the facts it relies on, in square brackets, e.g. [F2, F5].
- Do not invent causes. Where the facts do not say why, say what to ask or check."""

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def facts(review):
    """The facts the AI may use: id -> (text, source)."""
    amounts, counts = totals(review)
    out = {"F0": (f"In total, {money(sum(amounts.values()))} of the plan needs a second look: "
                  f"file errors {money(amounts['File errors'])} ({counts['File errors']} found), "
                  f"past forecasts {money(amounts['Past forecasts'])} ({counts['Past forecasts']} accounts), "
                  f"assumptions {money(amounts['Assumptions'])} ({counts['Assumptions']} that differ from the "
                  f"public figure).", "Plan Auditor summary")}
    sized = review["findings"].dropna(subset=["amount_usd"]).head(MAX_FACTS)
    for n, f in enumerate(sized.to_dict("records"), start=1):
        source = f["where"]
        if f["kind"] == "assumption":
            source = "Assumptions sheet · " + review["public_sources"].get(f["key"], "public figure")
        elif f["kind"] == "bias":
            source = f"History sheet · {f['key']}"
        out[f"F{n}"] = (f"{f['check']}: {f['problem']} ({f['key']}). {f['note']} "
                        f"Money in question: {money(f['amount_usd'])}.", source)
    return out


SHORT = re.compile(r"(\d+(?:\.\d+)?)([KM])\b")


def _numbers(text):
    return {n.replace(",", "") for n in NUMBER.findall(text)}


def _allowed(text):
    """The numbers in a fact, plus the same amounts written out in full: $148K may appear as $148,000."""
    numbers = _numbers(text)
    for value, unit in SHORT.findall(text):
        numbers.add(f"{float(value) * (1_000 if unit == 'K' else 1_000_000):.0f}")
    return numbers


def check_draft(text, given):
    """Return (paragraphs, problems). paragraphs: [(text without the ids, [source, ...])]."""
    allowed = set().union(*(_allowed(t) for t, _s in given.values()))
    problems, paragraphs = [], []
    for block in [b.strip() for b in text.split("\n") if b.strip()]:
        cited = re.findall(r"\[((?:F\d+\s*,?\s*)+)\]", block)
        ids = [i.strip() for group in cited for i in group.split(",") if i.strip()]
        body = re.sub(r"\s*\[(?:F\d+\s*,?\s*)+\]", "", block).strip()
        if not ids or any(i not in given for i in ids):
            problems.append(f"Paragraph without a valid source: {body[:60]}…")
        unknown = sorted(_numbers(body) - allowed)
        if unknown:
            problems.append(f"Numbers not in the facts: {', '.join(unknown)}")
        sources = list(dict.fromkeys(given[i][1] for i in ids if i in given))
        paragraphs.append((body, sources))
    if not paragraphs:
        problems.append("The draft is empty.")
    return paragraphs, problems


def draft(review, api_key, model=MODEL):
    """Ask the AI for a memo and check it. Returns a dict; "problems" is empty when the draft passed."""
    from openai import OpenAI  # imported here so the app runs without it until someone asks for a draft

    given = facts(review)
    listing = "\n".join(f"{i}: {text}" for i, (text, _source) in given.items())
    response = OpenAI(api_key=api_key).responses.create(
        model=model, instructions=INSTRUCTIONS, temperature=0.2,
        input=f"Budget: {review['label']}\n\nFacts:\n{listing}")
    paragraphs, problems = check_draft(response.output_text, given)
    usage = response.usage
    return {"paragraphs": paragraphs, "problems": problems, "model": response.model,
            "date": date.today().isoformat(), "raw": response.output_text,
            "tokens": {"input": usage.input_tokens, "output": usage.output_tokens} if usage else None}


def save(result, path):
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")


def load(path):
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    result["paragraphs"] = [(text, sources) for text, sources in result["paragraphs"]]
    return result
