"""The only file of this function that talks to Catalyst."""
import json

import zcatalyst_sdk
from requests import RequestException
from zcatalyst_sdk.exceptions import CatalystError

PAGE = 300  # a SELECT returns at most 300 rows and does not say when there are more
BATCH = 100


class StoreError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def describe(error):
    """Text for the log. str(error) also holds `value`, which can contain tokens."""
    if isinstance(error, CatalystError):
        return f"{error.code} (status {error.status_code})"
    return type(error).__name__


def number(day):
    """"2026-12-24" becomes 20261224."""
    return int(day.replace("-", ""))


class WriteStore:
    def __init__(self, context):
        try:
            # Admin scope: a scheduled job has no signed-in user.
            # Pass the context as `req`: the first positional argument is an app name.
            self._app = zcatalyst_sdk.initialize(req=context, scope="admin")
        except CatalystError as error:
            raise StoreError(f"SDK did not start: {describe(error)}") from None

    def days_from(self, first):
        found, after = {}, number(first) - 1
        while True:
            rows = self._query(
                f"SELECT ROWID, rate_day, day_no, prev_day, rates_json FROM RateDays "
                f"WHERE day_no > {int(after)} ORDER BY day_no ASC LIMIT {PAGE}", "RateDays")
            for row in rows:
                found[row["rate_day"]] = {
                    "row_id": str(row["ROWID"]), "prev_day": row["prev_day"],
                    "rates": json.loads(row["rates_json"]),
                }
            if len(rows) < PAGE:
                return found
            after = rows[-1]["day_no"]

    def insert_days(self, days):
        rows = [{
            "rate_day": day, "day_no": number(day), "prev_day": value["prev_day"],
            "rates_json": json.dumps(value["rates"]),
        } for day, value in days]
        for start in range(0, len(rows), BATCH):
            batch = rows[start:start + BATCH]
            try:
                self._insert(batch)
            except StoreError as error:
                if error.code != "DUPLICATE_VALUE":
                    raise
                # Another run stored some of these days. rate_day is unique, so add the rest one by one.
                for row in batch:
                    self._insert_once(row)

    def update_days(self, changes):
        # Two runs can both do this. That is harmless: both write what the ECB file says.
        rows = [{"ROWID": row_id, "prev_day": value["prev_day"], "rates_json": json.dumps(value["rates"])}
                for row_id, value in changes]
        for start in range(0, len(rows), BATCH):
            batch = rows[start:start + BATCH]
            self._call(lambda batch=batch: self._app.datastore().table("RateDays").update_rows(batch))

    def save_check(self, at_ms):
        """Remember that the ECB gave a good answer. Whoever writes last wins, which is fine here."""
        update = f"UPDATE RateStatus SET last_ok_at = {int(at_ms)} WHERE status_key = 'ecb'"
        if self._query(update, "RateStatus"):
            return
        try:
            self._call(lambda: self._app.datastore().table("RateStatus").insert_row(
                {"status_key": "ecb", "last_ok_at": int(at_ms)}))
        except StoreError as error:
            if error.code != "DUPLICATE_VALUE":
                raise
            self._query(update, "RateStatus")

    def _insert(self, rows):
        self._call(lambda: self._app.datastore().table("RateDays").insert_rows(rows))

    def _insert_once(self, row):
        try:
            self._insert([row])
        except StoreError as error:
            if error.code != "DUPLICATE_VALUE":
                raise

    def _query(self, zcql, table):
        rows = self._call(lambda: self._app.zcql().execute_query(zcql))
        return [row[table] for row in rows or []]

    def _call(self, action):
        try:
            return action()
        except (CatalystError, RequestException) as error:
            raise StoreError(f"Data Store: {describe(error)}", getattr(error, "code", None)) from None
