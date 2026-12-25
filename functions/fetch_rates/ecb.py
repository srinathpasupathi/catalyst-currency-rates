"""Downloads and checks the ECB file. No Catalyst imports."""
import io
import re
import time
from datetime import date, timedelta
from xml.etree import ElementTree

import requests

BASE_URL = "https://www.ecb.europa.eu/stats/eurofxref/"
RECENT = "eurofxref-hist-90d.xml"  # the last 90 days, so a few missed runs heal by themselves
FULL = "eurofxref-hist.xml"        # every day since 4 January 1999
MAX_BYTES = 30_000_000
MAX_SECONDS = 180
RATE = re.compile(r"[0-9]{1,9}(\.[0-9]{1,9})?")
CURRENCY = re.compile(r"[A-Z]{3}")
FIRST = "none"  # prev_day of a day when the file does not show what came before it


class SourceError(Exception):
    pass


def download(full=False):
    started = time.monotonic()
    body = bytearray()
    try:
        with requests.get(BASE_URL + (FULL if full else RECENT), stream=True, timeout=(10, 30),
                          allow_redirects=False) as answer:
            if answer.status_code != 200:
                raise SourceError(f"the ECB answered with status {answer.status_code}")
            for chunk in answer.iter_content(65536):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise SourceError("the file is larger than expected")
                if time.monotonic() - started > MAX_SECONDS:
                    raise SourceError("the download took too long")
    except requests.RequestException as error:
        raise SourceError(f"the ECB could not be reached: {type(error).__name__}") from None
    return bytes(body)


def parse(body, today):
    """Returns {"2026-12-24": {"rates": {"USD": "1.0695"}, "prev_day": "2026-12-23"}}, oldest first.

    One bad value refuses the whole file. Rates stay strings, exactly as published.
    """
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise SourceError("the file has a DOCTYPE, which the ECB file does not have")
    days = {}
    try:
        for _, element in ElementTree.iterparse(io.BytesIO(body)):
            if element.tag.endswith("}Cube") and "time" in element.attrib:
                day = element.attrib["time"]
                if day in days:
                    raise SourceError(f"{day} is in the file twice")
                days[_check_day(day, today)] = _rates(day, element)
                element.clear()  # keeps memory low with the full file
    except ElementTree.ParseError:
        raise SourceError("the file is not complete XML") from None
    if not days:
        raise SourceError("the file has no rates in it")
    result, previous = {}, FIRST
    for day in sorted(days):
        result[day] = {"rates": days[day], "prev_day": previous}
        previous = day
    return result


def _check_day(text, today):
    try:
        if len(text) != 10 or date.fromisoformat(text) > today + timedelta(days=1):
            raise ValueError
    except ValueError:
        raise SourceError("the file has a wrong date in it") from None
    return text


def _rates(day, element):
    rates = {}
    for item in element:
        currency, rate = item.get("currency", ""), item.get("rate", "")
        if not CURRENCY.fullmatch(currency) or currency in rates:
            raise SourceError(f"{day} has a wrong currency in it")
        if not RATE.fullmatch(rate) or not rate.strip("0."):
            raise SourceError(f"{day} has a wrong rate for {currency}")
        rates[currency] = rate
    if "USD" not in rates:
        raise SourceError(f"{day} has no USD rate")
    return rates
