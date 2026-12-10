"""Public figures for the assumptions check: a dated CSV, refreshed from the Bank of Israel when it answers.

The Bank of Israel publishes an open SDMX service. Two series are used:
  EXR / RER_USD_ILS   the representative shekel-per-dollar rate (daily)
  BR  / MNT_RIB_BOI_D the Bank of Israel policy interest rate (daily)
Inflation and wage growth come from the Central Bureau of Statistics and stay in the CSV, with their date.

Run `python public_figures.py` to refresh data/public_figures.csv from the live service.
"""
import io
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
CSV = HERE / "data" / "public_figures.csv"
BASE = "https://edge.boi.gov.il/FusionEdgeServer/sdmx/v2/data/dataflow/BOI.STATISTICS"
LIVE = {
    "Shekels per dollar": {"flow": "EXR/1.0/RER_USD_ILS", "series": "RER_USD_ILS", "what": "Representative rate",
                           "link": "https://www.boi.org.il/en/economic-roles/financial-markets/exchange-rates/"},
    "Interest rate": {"flow": "BR/1.0", "series": "MNT_RIB_BOI_D", "what": "Policy rate",
                      "link": "https://www.boi.org.il/en/economic-roles/monetary-policy/interest-rate/"},
}
TIMEOUT = 4  # seconds; a visitor should never wait on a slow public service


def _last_value(flow, series, timeout=TIMEOUT):
    """(value, 'YYYY-MM-DD') of the latest observation of one series, or None if the service does not answer."""
    import requests
    url = f"{BASE}/{flow}?format=csv&lastNObservations=1"
    table = pd.read_csv(io.StringIO(requests.get(url, timeout=timeout).text))
    row = table[table.SERIES_CODE == series].iloc[0]
    return float(row.OBS_VALUE), str(row.TIME_PERIOD)


def fetch_bank_of_israel(timeout=TIMEOUT):
    """{assumption: (value, as_of text, link)} for the series the Bank of Israel answers right now."""
    out = {}
    for name, spec in LIVE.items():
        try:
            value, day = _last_value(spec["flow"], spec["series"], timeout)
        except Exception:
            continue
        when = datetime.strptime(day, "%Y-%m-%d")
        out[name] = (value, f"{spec['what']}, {when.day} {when:%b %Y}", spec["link"])
    return out


def saved_table():
    return pd.read_csv(CSV)


def current_table(live=True):
    """The saved CSV, with the Bank of Israel rows replaced by today's figures when the service answers.

    Adds a column "live" (True for rows refreshed just now) so the screen can say which figures are from today.
    """
    table = saved_table()
    table["live"] = False
    if not live:
        return table
    for name, (value, as_of, link) in fetch_bank_of_israel().items():
        hit = table.assumption == name
        table.loc[hit, ["public_value", "as_of", "link", "live"]] = [value, as_of, link, True]
    return table


def main():
    before = saved_table().set_index("assumption").public_value
    table = current_table(live=True)
    if not table.live.any():
        print("The Bank of Israel service did not answer; the CSV was left as it was.")
        return
    table.drop(columns="live").to_csv(CSV, index=False)
    for row in table[table.live].itertuples():
        print(f"{row.assumption}: {before[row.assumption]:g} -> {row.public_value:g} ({row.as_of})")
    print(f"Saved {CSV}")


if __name__ == "__main__":
    main()
