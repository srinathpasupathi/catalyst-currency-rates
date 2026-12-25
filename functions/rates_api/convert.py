"""Picking the day and converting the amount. No Catalyst imports, and no floats."""
import re
from datetime import date
from fractions import Fraction

# Currencies without a minor unit in ISO 4217, of those the ECB publishes today.
WHOLE_UNITS = {"ISK", "JPY", "KRW"}
MAX_DECIMALS = 10
AMOUNT = re.compile(r"[0-9]{1,15}(\.[0-9]{1,10})?")
CURRENCY = re.compile(r"[A-Z]{3}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def bad(message):
    return ApiError(400, "bad_request", message)


def parse_amount(text):
    if not AMOUNT.fullmatch(text or ""):
        raise bad("amount must look like 1250 or 1250.50: up to 15 digits, a dot, up to 10 more")
    return Fraction(text)


def parse_currency(text, name):
    code = (text or "").upper()
    if not CURRENCY.fullmatch(code):
        raise bad(f"{name} must be a three-letter currency code like USD")
    return code


def parse_day(text, today):
    """None means: use the newest day that is stored."""
    if text is None:
        return None
    try:
        if not DAY.fullmatch(text):
            raise ValueError
        day = date.fromisoformat(text)
    except ValueError:
        raise bad("date must be a real date like 2026-12-24") from None
    if day > today:
        raise bad("date is in the future (UTC)")
    return day


def parse_decimals(text, currency):
    if text is None:
        return 0 if currency in WHOLE_UNITS else 2
    if not re.fullmatch(r"[0-9]{1,2}", text) or int(text) > MAX_DECIMALS:
        raise bad(f"decimals must be 0 to {MAX_DECIMALS}")
    return int(text)


def round_half_up(value, decimals):
    """Exact Fraction in, string out. The only place where anything is rounded."""
    scaled = value * 10**decimals
    units = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    if decimals == 0:
        return str(units)
    digits = str(units).rjust(decimals + 1, "0")
    return f"{digits[:-decimals]}.{digits[-decimals:]}"


def convert(amount, euro_from, euro_to, decimals):
    """The rates say how much one euro is worth, as published, in strings."""
    return round_half_up(amount * Fraction(euro_to) / Fraction(euro_from), decimals)


def choose_day(wanted, before, after):
    """Decide which stored day answers for `wanted`.

    before: the newest stored day that is not later than `wanted`, or None.
    after:  the oldest stored day that is later than `wanted`, or None.
    Each stored day names the published day before it. That link is the proof that
    nothing was published in between, so a day we failed to store is never taken
    for a holiday.
    """
    if before is None:
        raise ApiError(404, "no_rates_for_date", "There are no stored rates on or before this date")
    if before["day"] == wanted:
        return {"exact_date": True, "final": True, "days_before": 0, "note": None}
    days = (wanted - before["day"]).days
    if after is None:
        return {
            "exact_date": False, "final": False, "days_before": days,
            "note": f"No rates are stored for {wanted} yet, so the last stored day, {before['day']}, "
                    "was used. The ECB publishes none on weekends and TARGET holidays. "
                    "If it publishes rates for this date later, this answer will change.",
        }
    if after["prev_day"] != before["day"].isoformat():
        raise ApiError(503, "rates_missing", "Rates around this date are not stored completely. "
                                             "Run fetch_rates with a `from` parameter")
    return {
        "exact_date": False, "final": True, "days_before": days,
        "note": f"The ECB published no rates for {wanted} (weekend or holiday), "
                f"so the last published day, {before['day']}, was used.",
    }


def rate_of(row, currency):
    if currency == "EUR":
        return "1"
    if currency not in row["rates"]:
        raise ApiError(404, "currency_not_published",
                       f"The ECB rates of {row['day']} have no {currency}")
    return row["rates"][currency]
