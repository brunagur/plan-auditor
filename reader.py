"""Read budget files that were not made for Plan Auditor.

Other companies' spreadsheets name things differently and lay them out differently. This module
guesses what each sheet and column is, turns a wide layout (one column per month) into the long one
the checks use, fills in what is missing with a sensible default, and says what it could not find.

Nothing here calls an AI: it is name matching and a few rules, so a wrong guess can be corrected
by the person on screen before the checks run.
"""
import io
import re
from datetime import datetime

import pandas as pd
from openpyxl.utils import get_column_letter

# What each role may be called, in English and in Hebrew. Matching ignores case, spaces and punctuation.
SYNONYMS = {
    "department": ["department", "dept", "division", "business unit", "bu", "function", "area", "segment",
                   "מחלקה", "אגף", "חטיבה", "יחידה עסקית"],
    "cost_center": ["cost center", "cost centre", "costcenter", "cc", "center", "centre", "team", "unit",
                    "profit center", "location", "site", "region", "fund", "project",
                    "מרכז עלות", "מרכז רווח", "צוות", "יחידה", "אתר", "פרויקט"],
    "account": ["account", "acct", "gl account", "gl", "line item", "line", "category", "expense", "expense type",
                "item", "description", "nature", "subaccount",
                "חשבון", "סעיף", "סעיף תקציבי", "קטגוריה", "תיאור", "פריט"],
    "type": ["type", "kind", "cost or revenue", "p&l line", "pl line", "class", "סוג"],
    "paid_in": ["paid in", "currency", "ccy", "cur", "curr", "fx", "מטבע"],
    "month": ["month", "period", "date", "mth", "fiscal period", "yyyymm", "חודש", "תקופה", "תאריך"],
    "amount": ["amount usd", "amount", "usd", "value", "budget", "plan", "planned", "fy", "total", "sum", "cost",
               "spend", "amount in usd", "budget usd", "plan usd",
               "סכום", "תקציב", "תכנון", "תוכנית", "סכום בדולרים"],
    "forecast": ["forecast usd", "forecast", "fcst", "budget", "plan", "planned", "expected", "estimate",
                 "תחזית", "תקציב", "תכנון", "צפי"],
    "actual": ["actual usd", "actual", "actuals", "act", "real", "spent", "spend", "realized", "realised",
               "ytd actual", "בפועל", "ביצוע"],
    "stated_total": ["stated total costs usd", "stated total", "subtotal", "total costs", "total", "department total",
                     "total usd", "sum", "סהכ", "סיכום", "סך הכל", "סהכ הוצאות"],
    "assumption": ["assumption", "parameter", "driver", "name", "item", "variable", "indicator",
                   "הנחה", "פרמטר", "שם", "משתנה"],
    "plan_value": ["plan value", "plan", "value", "rate", "assumed", "budget value", "planned",
                   "ערך בתוכנית", "ערך", "שיעור", "תכנון"],
    "unit": ["unit", "units", "measure", "uom", "יחידת מידה", "יחידות"],
    "public_value": ["public value", "public", "published", "official", "benchmark", "reference", "market",
                     "actual", "latest", "ערך ציבורי", "ציבורי", "רשמי", "פורסם"],
    "source": ["source", "from", "publisher", "מקור"],
}
# Words that say whether a line is a cost or revenue, in a "type" column.
TYPE_WORDS = {"Cost": ("cost", "costs", "expense", "expenses", "opex", "spend", "הוצאה", "הוצאות", "עלות"),
              "Revenue": ("revenue", "revenues", "income", "sales", "הכנסה", "הכנסות", "מכירות")}
ROLES_BY_SHEET = {
    "budget": ["department", "cost_center", "account", "type", "paid_in", "month", "amount"],
    "history": ["department", "account", "type", "month", "forecast", "actual"],
    "subtotals": ["department", "month", "stated_total"],
    "assumptions": ["assumption", "plan_value", "unit"],
    "public": ["assumption", "public_value", "unit", "source"],
}
NEEDED = {"budget": ["account", "amount"], "history": ["account", "forecast", "actual"],
          "subtotals": ["department", "month", "stated_total"], "assumptions": ["assumption", "plan_value"],
          "public": ["assumption", "public_value"]}
MONTH_NAMES = {m.lower(): i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
HEBREW_MONTHS = {m: i for i, m in enumerate(
    ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"],
    start=1)}
REVENUE_WORDS = ("revenue", "sales", "income", "turnover", "rebate", "הכנסות", "הכנסה", "מכירות")


def _norm(name):
    """Lower case, letters in any alphabet and digits only, single spaces."""
    return re.sub(r"[^\w&]+", " ", str(name).lower()).replace("_", " ").strip()


def _number(series):
    """Numbers that arrive as text: '1,200', '$1,200', '₪1,200', '(1,200)' for a negative, '1 200'."""
    if pd.api.types.is_numeric_dtype(series):
        return series
    text = series.astype(str).str.strip()
    negative = text.str.match(r"^\(.*\)$")
    numbers = pd.to_numeric(text.map(_plain_number), errors="coerce")
    return numbers.where(~negative, -numbers.abs())


def _plain_number(text):
    """'1,200' -> '1200', '1.234,56' -> '1234.56', '12,5' -> '12.5', '₪ 9,800' -> '9800'; '' when there is none."""
    body = re.sub(r"^[\s(₪$€£¥]+|[\s)%]+$|(?<=\d)\s+(?=\d{3})", "", str(text).strip())  # money signs, (), %, 1 200
    if not re.fullmatch(r"-?[\d.,]+", body) or not re.search(r"\d", body):
        return ""  # dates such as 01/2027 or 2027-03, codes and words are not numbers
    if "," in body and "." in body:
        # Both present: the last one is the decimal mark.
        decimal = "," if body.rfind(",") > body.rfind(".") else "."
        body = body.replace("." if decimal == "," else ",", "").replace(",", ".")
    elif "," in body:
        # A comma followed by exactly three digits is a thousands separator; otherwise it is the decimal mark.
        body = body.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", body) else body.replace(",", ".")
    return body


def value_type(value, account=None):
    """'Cost' or 'Revenue' from a type cell in English or Hebrew, else from the account name."""
    word = _norm(value) if value is not None and not (isinstance(value, float) and pd.isna(value)) else ""
    for kind, words in TYPE_WORDS.items():
        if word in words:
            return kind
    return _value_type(account)


def parse_month(value, default_year=None):
    """'2027-03', 'Mar-27', 'March 2027', 202703, a date, or 'Mar' with a default year -> '2027-03'."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return f"{value.year}-{value.month:02d}"
    text = str(value).strip()
    m = re.fullmatch(r"(\d{4})[-/. ]?(\d{1,2})(?:[-/. ]?\d{1,2})?", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1))}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"(\d{1,2})[-/. ](\d{4})", text)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{int(m.group(2))}-{int(m.group(1)):02d}"
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)  # 01/03/2027 or 03/01/2027: take the month
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        if month > 12 and day <= 12:
            day, month = month, day
        if 1 <= month <= 12:
            return f"{int(m.group(3))}-{month:02d}"
    for name, number in HEBREW_MONTHS.items():  # ינואר 2027, 2027 ינואר
        if name in text:
            year = re.search(r"\d{4}|\d{2}\b", text)
            if year or default_year:
                year = int(year.group()) if year else int(default_year)
                return f"{year + 2000 if year < 100 else year}-{number:02d}"
            return None
    m = re.fullmatch(r"(\d{4})[-/. ']*([a-z]{3})[a-z]*", text.lower())  # 2027 March, 2027-Mar
    if m and m.group(2) in MONTH_NAMES:
        return f"{int(m.group(1))}-{MONTH_NAMES[m.group(2)]:02d}"
    m = re.fullmatch(r"([a-z]{3})[a-z]*[-/. ']*(\d{2}|\d{4})?", text.lower())
    if m and m.group(1) in MONTH_NAMES:
        year = m.group(2)
        if year is None:
            if default_year is None:
                return None
            year = default_year
        year = int(year)
        year = year + 2000 if year < 100 else year
        return f"{year}-{MONTH_NAMES[m.group(1)]:02d}"
    return None


def guess_columns(columns, roles):
    """Guess which column plays which role, by name. Returns {role: column} for the roles it found."""
    normalized = {c: _norm(c) for c in columns}
    found, taken = {}, set()
    for role in roles:
        best, best_score = None, (0, 0)
        for column, name in normalized.items():
            if column in taken:
                continue
            score = (0, 0)
            for rank, synonym in enumerate(SYNONYMS[role]):
                if name == synonym or name.replace(" ", "") == synonym.replace(" ", ""):
                    score = (3, -rank)  # the name itself
                    break
                if re.search(rf"\b{re.escape(synonym)}\b", name):
                    # A name that contains the word. A code or id column ("Account ID") loses to a plain one,
                    # and the role's usual word ("account") beats a looser one ("description").
                    level = 1 if re.search(r"\b(id|code|no|number|key)\b", name) else 2
                    score = max(score, (level, -rank))
            if score > best_score:
                best, best_score = column, score
            if best_score[0] == 3:
                break
        if best is not None:
            found[role], taken = best, taken | {best}
    if "department" not in found and "cost_center" in found and "department" in roles:
        # Two columns that both look like a cost center ("Unit", "Team"): the first is the department.
        second = guess_columns([c for c in columns if c not in found.values()], ["cost_center"])
        if second:
            found["department"], found["cost_center"] = found["cost_center"], second["cost_center"]
    return found


def month_columns(columns):
    """The columns whose header is a month, with the month each one means."""
    months = {c: parse_month(c) for c in columns}
    months = {c: m for c, m in months.items() if m}
    if len(months) < 3:
        bare = {c: _norm(c) for c in columns}
        bare = {c: n for c, n in bare.items() if n in MONTH_NAMES}
        if len(bare) >= 3:
            return {c: f"{{year}}-{MONTH_NAMES[n]:02d}" for c, n in bare.items()}
        return {}
    return months


def is_wide(table):
    return len(month_columns(table.columns)) >= 3


def to_long(table, value_name, year=None):
    """One column per month -> one row per month."""
    months = month_columns(table.columns)
    table = table.copy()
    table[SHEET_ROW] = sheet_rows(table)
    id_columns = [c for c in table.columns if c not in months]
    long = table.melt(id_vars=id_columns, value_vars=list(months), var_name="month", value_name=value_name)
    long[SOURCE_COLUMN] = long["month"]
    long["month"] = long["month"].map(lambda c: months[c].replace("{year}", str(year or datetime.now().year + 1)))
    return long.set_index(SHEET_ROW)


def classify_sheet(table):
    """What a sheet most likely is, from its columns: budget, history, subtotals, assumptions, public or None."""
    roles = {kind: guess_columns(table.columns, ROLES_BY_SHEET[kind]) for kind in ROLES_BY_SHEET}
    wide = is_wide(table)
    if "forecast" in roles["history"] and "actual" in roles["history"]:
        return "history"
    if "public_value" in roles["public"] and "assumption" in roles["public"] and not wide:
        return "public"
    if "assumption" in roles["assumptions"] and "plan_value" in roles["assumptions"] and len(table) <= 40 \
            and not wide and "account" not in roles["budget"]:
        return "assumptions"
    if "stated_total" in roles["subtotals"] and "account" not in roles["budget"] and not wide \
            and ("department" in roles["subtotals"] and "month" in roles["subtotals"]):
        return "subtotals"
    if ("account" in roles["budget"] or "department" in roles["budget"]) and (wide or "amount" in roles["budget"]):
        return "budget"
    return None


def code_stamp():
    """A short fingerprint of this file, so cached results of an older reader are not reused after an update."""
    import hashlib
    from pathlib import Path
    return hashlib.md5(Path(__file__).read_bytes()).hexdigest()[:12]


SHEET_ROW = "sheet_row"  # index name of a table read from a file: the Excel row of each line
EXCEL_COLUMNS = "excel_columns"  # table.attrs key: {column name: Excel column letter}
SOURCE_COLUMN = "source_column"  # in a table made long: the month column each value came from


def column_letters(table):
    """{column name: Excel letter} for a table read with read_workbook, else {}."""
    return dict(getattr(table, "attrs", {}).get(EXCEL_COLUMNS, {}))


def cell_refs(table, letters, value_column=None):
    """'N22'-style cell of each line: the month column of a wide table, else the value column. None when
    the file gave no letters."""
    rows = sheet_rows(table)
    if SOURCE_COLUMN in table.columns:
        cols = table[SOURCE_COLUMN].map(letters).tolist()
    else:
        cols = [letters.get(value_column)] * len(table)
    return [f"{c}{int(r)}" if isinstance(c, str) and c else None for c, r in zip(cols, rows)]


def sheet_rows(table):
    """The spreadsheet row of each line: kept from the file when it was read with read_workbook,
    otherwise counted from the top with the header on row 1."""
    if table.index.name == SHEET_ROW:
        return table.index.to_numpy()
    return (table.index + 2).to_numpy()


def read_workbook(file):
    """Every sheet of an Excel or CSV file, as {name: table}, with the header found and the mess dropped:
    title lines above the header, blank rows and columns, note lines with a single cell."""
    name = getattr(file, "name", str(file)).lower()
    if name.endswith(".csv"):
        sheets = {"Sheet1": _read_csv(file)}
    else:
        sheets = pd.read_excel(file, sheet_name=None, header=None)
    out = {}
    for sheet, raw in sheets.items():
        table = with_header(raw)
        if table is not None and len(table) and len(table.columns) >= 2:
            out[sheet] = numbers_from_text(table) if name.endswith(".csv") else table
    return out


def numbers_from_text(table):
    """In a CSV every cell arrives as text: cells that read as numbers ('1,200', '1.234,56', '(300)') become
    numbers, and only the rest stay text. Excel files keep their text cells, because there a number typed as
    text is a real finding."""
    table = table.copy()
    for column in table.columns:
        if pd.api.types.is_numeric_dtype(table[column]):
            continue
        parsed = _number(table[column])
        if parsed.notna().sum() >= 0.5 * table[column].notna().sum() and parsed.notna().any():
            table[column] = table[column].where(parsed.isna(), parsed)
    return table.infer_objects()


def _header_name(value, position):
    """A header cell as text: a real date becomes '2027-03', a blank becomes 'Unnamed: 4'."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return f"Unnamed: {position}"
    if isinstance(value, (datetime, pd.Timestamp)):
        return f"{value.year}-{value.month:02d}"
    return str(value).strip()


def _read_csv(file):
    """A CSV with any separator (comma, semicolon, tab) and the usual encodings (UTF-8, Windows Hebrew, Latin)."""
    data = file.read() if hasattr(file, "read") else open(file, "rb").read()
    if isinstance(data, str):
        data = data.encode("utf-8")
    for encoding in ("utf-8-sig", "cp1255", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    counts = {sep: sample.count(sep) for sep in (",", ";", "\t", "|")}
    sep = max(counts, key=counts.get) if max(counts.values()) else ","
    return pd.read_csv(io.StringIO(text), header=None, sep=sep, engine="python")


def with_header(raw):
    """Find the header row of a sheet read without one, and return the table below it."""
    raw = raw.dropna(how="all").dropna(axis=1, how="all")
    if raw.empty:
        return None
    counts = raw.notna().sum(axis=1)
    top = raw.head(15)
    header_at = None
    for index, row in top.iterrows():
        cells = row.dropna()
        texty = sum(isinstance(v, (str, datetime, pd.Timestamp)) for v in cells)  # month headers can be dates
        if len(cells) >= 3 and texty >= 0.6 * len(cells) and len(cells) >= 0.6 * counts.max():
            header_at = index
            break
    if header_at is None:
        header_at = raw.index[0]
    header = raw.loc[header_at]
    table = raw.loc[raw.index > header_at].copy()
    positions = list(table.columns)  # the column's place in the file, before any column is dropped
    names = [_header_name(c, i) for i, c in enumerate(header)]
    table.columns = names
    table = table.dropna(axis=1, how="all")
    table = table[table.notna().sum(axis=1) >= 2]  # a line with a single cell is a note, not data
    table = table.infer_objects()
    table.index = pd.Index(table.index + 1, name=SHEET_ROW)  # the row a person sees in the spreadsheet
    letters = {name: get_column_letter(int(position) + 1) for name, position in zip(names, positions)}
    table.attrs[EXCEL_COLUMNS] = {name: letters[name] for name in table.columns if name in letters}
    return table


TOTAL_ROW = re.compile(r"^(grand\s+)?(total|sum|subtotal|סה.?כ|סיכום)\b\s*", re.IGNORECASE)


def split_total_rows(table):
    """Rows whose text starts with 'Total ...' are not lines: return (lines, totals with a 'total_of' column)."""
    is_total = pd.Series(False, index=table.index)
    label = pd.Series(None, index=table.index, dtype=object)
    for column in table.columns:
        if pd.api.types.is_numeric_dtype(table[column]) or pd.api.types.is_datetime64_any_dtype(table[column]):
            continue
        text = table[column].map(lambda v: v.strip() if isinstance(v, str) else "")
        hit = text.str.match(TOTAL_ROW)
        label = label.where(~(hit & label.isna()), text.str.replace(TOTAL_ROW, "", regex=True).str.strip())
        is_total |= hit
    totals = table[is_total].assign(total_of=label[is_total])
    return table[~is_total], totals


def plan_reading(sheets):
    """Decide what to do with each sheet. Returns a dict the screen can show and the person can correct:

    {"budget": {"sheet": name, "wide": bool, "columns": {role: column}}, "history": {...} or None, ...}
    """
    plan = {kind: None for kind in ROLES_BY_SHEET}
    for name, table in sheets.items():
        kind = classify_sheet(table)
        if kind and plan[kind] is None:
            roles = ROLES_BY_SHEET[kind]
            wide = kind in ("budget", "history") and is_wide(table)
            columns = guess_columns(table.columns, roles)
            if wide:  # the months are the columns: a 'Total' or 'Period' column is not the amount or the month
                columns = {r: c for r, c in columns.items() if r not in ("amount", "month", "actual")}
            plan[kind] = {"sheet": name, "wide": wide, "columns": columns}
    if plan["budget"] is None and plan["history"] is not None:
        # One "budget vs actual" table and nothing else: its forecast column for the latest year is the plan.
        plan["budget"] = budget_from_history(plan["history"], sheets[plan["history"]["sheet"]])
    if plan["budget"] is None:
        for name, table in sheets.items():
            if months_down(table) is not None:
                plan["budget"] = {"sheet": name, "wide": False, "transposed": True,
                                  "columns": {"department": "department", "account": "account",
                                              "month": "month", "amount": "amount"}}
                break
    return plan


def months_down(table):
    """The month column of a sheet laid out with the months down the rows and one column per account,
    or None when the sheet is not like that."""
    for column in table.columns[:2]:
        months = table[column].map(parse_month)
        if months.notna().sum() >= 6 and months.notna().mean() > 0.8:
            numeric = [c for c in table.columns if c != column and pd.to_numeric(table[c], errors="coerce").notna().mean() > 0.5]
            if len(numeric) >= 2:
                return column
    return None


def months_down_to_long(table):
    """Months down the rows, one column per account -> one row per account and month. A header such as
    'Sales - Travel' or 'Sales / Travel' gives the department and the account; otherwise the account is
    its own department. Keeps the file row (index) and the file column (SOURCE_COLUMN) of every value."""
    month_column = months_down(table)
    rows = sheet_rows(table)
    out = []
    for column in table.columns:
        if column == month_column or pd.to_numeric(table[column], errors="coerce").notna().mean() <= 0.5:
            continue
        parts = re.split(r"\s+[-/:|]\s+|\s*[/|]\s*", str(column), maxsplit=1)
        department, account = (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else (str(column).strip(),) * 2
        for row, month, value in zip(rows, table[month_column], table[column]):
            out.append({"department": department, "account": account, "month": month, "amount": value,
                        SOURCE_COLUMN: column, SHEET_ROW: row})
    long = pd.DataFrame(out)
    long["month"] = long["month"].map(parse_month)
    long = long[long.month.notna()]
    return long.set_index(SHEET_ROW)


def budget_from_history(history_plan, table):
    """A budget reading that takes the plan from the forecast column of a budget-vs-actual sheet."""
    h = history_plan["columns"]
    columns = {role: h[role] for role in ("department", "account", "type", "month") if role in h}
    columns["amount"] = h["forecast"]
    extra = guess_columns([c for c in table.columns if c not in h.values()], ["cost_center", "paid_in"])
    columns.update(extra)
    return {"sheet": history_plan["sheet"], "wide": history_plan["wide"], "columns": columns}


def same_sheet(plan):
    """True when the budget is read from the history sheet (one budget-vs-actual table)."""
    return bool(plan.get("budget") and plan.get("history") and plan["budget"]["sheet"] == plan["history"]["sheet"])


def latest_year(table, month_column):
    """The latest year among the months of a column, or None."""
    months = table[month_column].map(parse_month).dropna() if month_column in table.columns else pd.Series(dtype=str)
    return int(months.str[:4].astype(int).max()) if len(months) else None


def _value_type(account):
    return "Revenue" if any(w in str(account).lower() for w in REVENUE_WORDS) else "Cost"


def build_tables(sheets, plan, plan_year=None):
    """Turn the sheets into the five tables the checks use, following the plan.

    Returns (budget, subtotals, assumptions, history, public, notes). Missing optional parts come back
    empty or None, and notes says what was skipped and why.
    """
    notes = []

    def take(kind):
        p = plan.get(kind)
        if not p or p.get("sheet") not in sheets:
            return None, None
        table = sheets[p["sheet"]].copy()
        cols = dict(p.get("columns", {}))
        if p.get("transposed"):
            table = months_down_to_long(table)
        if p.get("wide"):
            value = "amount" if kind == "budget" else "actual"
            table = to_long(table, value, plan_year)
            cols["month"], cols[value] = "month", value
        return table, cols

    # Budget
    budget_totals = None
    letters = {kind: column_letters(sheets[p["sheet"]]) for kind, p in plan.items() if p and p.get("sheet") in sheets}
    if plan.get("budget") and plan["budget"].get("sheet") in sheets:
        # 'Total Sales' rows inside the budget are department subtotals, not lines.
        sheet_name = plan["budget"]["sheet"]
        lines, totals = split_total_rows(sheets[sheet_name])
        if len(totals):
            sheets = {**sheets, sheet_name: lines}
            budget_totals = totals
    table, cols = take("budget")
    if table is None:
        raise ValueError("No sheet looks like a budget. The budget needs at least an account (or department), "
                         "a month and an amount, or one column per month.")
    missing = [r for r in NEEDED["budget"] if r not in cols] + (["month"] if "month" not in cols else [])
    if missing:
        raise ValueError(f"In the budget sheet, no column was recognised as: {', '.join(missing)}.")
    budget = pd.DataFrame({
        "department": table[cols["department"]] if "department" in cols else table[cols["account"]],
        "cost_center": table[cols["cost_center"]] if "cost_center" in cols else "All",
        "account": table[cols["account"]] if "account" in cols else table[cols["department"]],
        "type": table[cols["type"]] if "type" in cols else table[cols.get("account", cols["department"])].map(_value_type),
        "paid_in": table[cols["paid_in"]] if "paid_in" in cols else "USD",
        "month": table[cols["month"]].map(parse_month),
        "amount_usd": table[cols["amount"]],
        "row": sheet_rows(table),
        "cell": cell_refs(table, letters.get("budget", {}), cols.get("amount")),
    })
    budget["type"] = [value_type(t, a) for t, a in zip(budget["type"], budget["account"])]
    budget["paid_in"] = budget["paid_in"].astype(str).str.upper().str.strip()
    for column in ("department", "cost_center", "account"):
        budget[column] = budget[column].astype(str).str.strip()
    budget = budget[budget.month.notna()].reset_index(drop=True)
    if budget.empty:
        raise ValueError("The months in the budget could not be read. Use 2027-03, Mar-27 or March 2027.")
    shared = same_sheet(plan)
    year = None
    if shared:
        # One budget-vs-actual table: the plan is its forecast for one year, the history is the months before.
        year = plan_year or int(budget.month.str[:4].astype(int).max())
        budget = budget[budget.month.str.startswith(f"{year}-")].reset_index(drop=True)
        if budget.empty:
            raise ValueError(f"The sheet has no months in {year}. Choose the year of the plan.")
        notes.append(f"One table of forecast and actual: the forecast for {year} is taken as the plan and the "
                     f"months before {year} as the history.")
    budget, spread_note = spread_annual_budget(budget)
    if spread_note:
        notes.append(spread_note)
    repeated = int(budget.duplicated(["department", "cost_center", "account", "month"], keep=False).sum())
    if repeated > max(20, len(budget) // 20):
        notes.append(f"{repeated:,} of {len(budget):,} lines share a department, cost center, account and month, "
                     "so they count as duplicates. If the file has more levels (division, program, project), "
                     "use 'Correct the reading' to take the level that tells lines apart as the cost center.")
    if "department" not in cols:
        notes.append("No department column: each account is treated as its own department.")
    if "cost_center" not in cols:
        notes.append("No cost center column: duplicates are judged by department, account and month.")
    if "paid_in" not in cols:
        notes.append("No currency column: every line is taken as paid in dollars, so a different exchange "
                     "rate would not change the plan.")

    # Subtotals
    table, cols = take("subtotals")
    if table is None and budget_totals is not None:
        subtotals = subtotals_from_total_rows(budget_totals, plan["budget"], plan_year, letters.get("budget", {}))
        notes.append(f"{len(budget_totals)} 'Total' rows inside the budget were taken as the department subtotals "
                     "and left out of the lines.")
    elif table is None:
        subtotals = pd.DataFrame(columns=["department", "month", "stated_total_costs_usd"])
        notes.append("No subtotals sheet: the check that re-adds department totals was skipped.")
    else:
        subtotals = pd.DataFrame({"department": table[cols["department"]].astype(str).str.strip(),
                                  "month": table[cols["month"]].map(parse_month),
                                  "stated_total_costs_usd": _number(table[cols["stated_total"]]),
                                  "row": sheet_rows(table), "sheet": "Subtotals sheet",
                                  "cell": cell_refs(table, letters.get("subtotals", {}), cols["stated_total"])})
        subtotals = subtotals.dropna(subset=["department", "month", "stated_total_costs_usd"]).reset_index(drop=True)

    # Assumptions and public figures
    table, cols = take("assumptions")
    if table is None:
        assumptions = pd.DataFrame(columns=["assumption", "plan_value", "unit"])
    else:
        assumptions = pd.DataFrame({"assumption": table[cols["assumption"]].astype(str).str.strip(),
                                    "plan_value": _number(table[cols["plan_value"]]),
                                    "unit": table[cols["unit"]].astype(str).str.strip() if "unit" in cols else ""})
        assumptions = assumptions.dropna(subset=["plan_value"]).reset_index(drop=True)
    table, cols = take("public")
    public = None
    if table is not None and len(assumptions):
        public = pd.DataFrame({"assumption": table[cols["assumption"]].astype(str).str.strip(),
                               "public_value": _number(table[cols["public_value"]])})
        for extra in ("source", "as_of", "link"):
            if extra in table.columns:
                public[extra] = table[extra]
            elif extra in cols:
                public[extra] = table[cols[extra]]
        public = public.dropna(subset=["public_value"]).reset_index(drop=True)
        if not assumptions.unit.astype(str).str.strip().any():
            notes.append("The assumptions have no unit column: each was compared in the unit of its public figure.")
    elif table is None and len(assumptions):
        notes.append("No public figures were given: the assumptions were listed but not compared.")
    elif table is not None:
        notes.append("Public figures were given but no assumptions sheet was found in the budget.")
    else:
        notes.append("No assumptions sheet: the assumptions check was skipped.")

    # History
    table, cols = take("history")
    if table is None:
        history = pd.DataFrame(columns=["department", "account", "type", "month", "forecast_usd", "actual_usd"])
        notes.append("No history of forecast and actual: the past forecasts check was skipped.")
    else:
        if "month" not in cols:
            raise ValueError("In the history sheet, no column was recognised as the month.")
        history = pd.DataFrame({
            "department": table[cols["department"]] if "department" in cols else table[cols["account"]],
            "account": table[cols["account"]],
            "type": [value_type(t, a) for t, a in zip(table[cols["type"]], table[cols["account"]])]
            if "type" in cols else table[cols["account"]].map(_value_type),
            "month": table[cols["month"]].map(parse_month),
            "forecast_usd": _number(table[cols["forecast"]]),
            "actual_usd": _number(table[cols["actual"]]),
        })
        for column in ("department", "account"):
            history[column] = history[column].astype(str).str.strip()
        history = history.dropna(subset=["month", "forecast_usd", "actual_usd"])
        if shared:
            history = history[history.month < f"{year}-01"]
        history = history.groupby(["department", "account", "type", "month"], as_index=False)[
            ["forecast_usd", "actual_usd"]].sum()
        if posted_once_a_year(history, "forecast_usd"):
            history = spread_annual_forecast(history)
            notes.append("The forecast in the history is posted once a year: it was spread over the months by "
                         "each account's own pattern in its other years (evenly where there is no other year).")
        if history.month.nunique() < 12:
            notes.append(f"Only {history.month.nunique()} months of history: an account needs 12 to be judged.")
    return budget, subtotals, assumptions, history, public, notes


def subtotals_from_total_rows(totals, budget_plan, plan_year=None, letters=None):
    """'Total Sales' rows of the budget sheet as the subtotals table (department, month, stated total)."""
    cols = budget_plan.get("columns", {})
    letters = letters or {}
    department = totals["total_of"].where(totals["total_of"].astype(bool), None)
    if "department" in cols and cols["department"] in totals.columns:
        department = department.fillna(totals[cols["department"]])
    if budget_plan.get("wide"):
        long = to_long(totals.assign(department=department), "stated_total", plan_year)
        return pd.DataFrame({"department": long["department"].astype(str).str.strip(), "month": long["month"],
                             "stated_total_costs_usd": _number(long["stated_total"]),
                             "row": sheet_rows(long), "sheet": "Budget sheet",
                             "cell": cell_refs(long, letters)}).dropna(
                                 subset=["department", "month", "stated_total_costs_usd"]).reset_index(drop=True)
    if "month" not in cols or "amount" not in cols:
        return pd.DataFrame(columns=["department", "month", "stated_total_costs_usd"])
    return pd.DataFrame({"department": department.astype(str).str.strip(),
                         "month": totals[cols["month"]].map(parse_month),
                         "stated_total_costs_usd": _number(totals[cols["amount"]]),
                         "row": sheet_rows(totals), "sheet": "Budget sheet",
                         "cell": cell_refs(totals, letters, cols["amount"])}).dropna(
                             subset=["department", "month", "stated_total_costs_usd"]).reset_index(drop=True)


# ---------- budgets posted once a year ----------

def posted_once_a_year(table, column, keys=("department", "account")):
    """True when, for most accounts, only one month a year holds a value in the column (the rest are 0)."""
    t = table[pd.to_numeric(table[column], errors="coerce").fillna(0) != 0]
    if table.month.nunique() < 12 or t.empty:
        return False
    months_with_value = t.groupby([*keys, t.month.str[:4]]).month.nunique()
    return len(months_with_value) >= 10 and float((months_with_value <= 1).mean()) > 0.8


def spread_annual_budget(budget):
    """A plan posted once a year becomes the same amount in every month of the plan. Returns (budget, note)."""
    line = ["department", "cost_center", "account"]
    if not posted_once_a_year(budget, "amount_usd", keys=line):
        return budget, None
    months = sorted(budget.month.unique())
    amount = pd.to_numeric(budget.amount_usd, errors="coerce").fillna(0)
    totals = budget.assign(amount_usd=amount).groupby(line + ["type", "paid_in"], as_index=False).amount_usd.sum()
    totals = totals[totals.amount_usd != 0]
    spread = totals.merge(pd.DataFrame({"month": months}), how="cross")
    spread["amount_usd"] = spread.amount_usd / len(months)
    spread = spread[["department", "cost_center", "account", "type", "paid_in", "month", "amount_usd"]]
    return spread.reset_index(drop=True), (
        f"The budget is posted once a year: each account's total was spread evenly over the {len(months)} "
        "months, so the month-by-month checks have nothing to say about its timing.")


def spread_annual_forecast(history):
    """Spread each year's forecast over its months by the account's own pattern in the other years.

    A month's own actual never shapes its own forecast; where an account has no other year, the spread
    is even over the months it has.
    """
    h = history.copy()
    year = h.month.str[:4]
    by_year = [h.department, h.account, year]
    annual = h.groupby(by_year).forecast_usd.transform("sum")
    total = h.groupby(by_year).actual_usd.transform("sum")
    share = (h.actual_usd / total).where(total > 0)
    by_month = [h.department, h.account, h.month.str[5:]]
    other_years = share.groupby(by_month).transform("count") - share.notna().astype(int)
    others = ((share.groupby(by_month).transform("sum") - share.fillna(0)) / other_years).clip(lower=0)
    others = others.where(other_years > 0)
    norm = others.groupby(by_year).transform("sum")
    weight = (others / norm).where(norm > 0)
    weight = weight.fillna(1 / h.groupby(by_year).month.transform("count"))
    h["forecast_usd"] = annual * weight
    return h
