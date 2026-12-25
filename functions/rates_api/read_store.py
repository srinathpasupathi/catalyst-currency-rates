"""The only file of this function that talks to Catalyst. It only reads."""
import json
from datetime import date

import zcatalyst_sdk
from requests import RequestException
from zcatalyst_sdk.exceptions import CatalystError


class StoreError(Exception):
    pass


def describe(error):
    """Text for the log. str(error) also holds `value`, which can contain tokens."""
    if isinstance(error, CatalystError):
        return f"{error.code} (status {error.status_code})"
    return type(error).__name__


class ReadStore:
    def __init__(self, request):
        try:
            # Admin scope: callers are not signed in, so there is no user to act as.
            # Pass the request as `req`: the first positional argument is an app name.
            self._app = zcatalyst_sdk.initialize(req=request, scope="admin")
        except CatalystError as error:
            raise StoreError(f"SDK did not start: {describe(error)}") from None

    def newest(self, not_after=None):
        where = "" if not_after is None else f" WHERE day_no <= {number(not_after)}"
        return self._day(f"{where} ORDER BY day_no DESC")

    def oldest_after(self, day):
        return self._day(f" WHERE day_no > {number(day)} ORDER BY day_no ASC")

    def last_checked_at(self):
        """Epoch milliseconds of the last good answer from the ECB, or None."""
        rows = self._query("SELECT last_ok_at FROM RateStatus WHERE status_key = 'ecb' LIMIT 1", "RateStatus")
        return int(rows[0]["last_ok_at"]) if rows else None

    def _day(self, rest):
        rows = self._query(f"SELECT rate_day, prev_day, rates_json FROM RateDays{rest} LIMIT 1", "RateDays")
        if not rows:
            return None
        row = rows[0]
        return {
            "day": date.fromisoformat(row["rate_day"]),
            "prev_day": row["prev_day"],
            "rates": json.loads(row["rates_json"]),  # the rates are strings in there
        }

    def _query(self, zcql, table):
        try:
            rows = self._app.zcql().execute_query(zcql)
        except (CatalystError, RequestException) as error:
            raise StoreError(f"Data Store: {describe(error)}") from None
        return [row[table] for row in rows or []]


def number(day):
    """2026-12-24 becomes 20261224. Only a real date object gets into a query."""
    return int(day.strftime("%Y%m%d"))
