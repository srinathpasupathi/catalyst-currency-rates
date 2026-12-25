import pathlib
import random
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction

import pytest

from convert import (ApiError, choose_day, convert, parse_amount, parse_currency, parse_day,
                     parse_decimals, rate_of, round_half_up)

TODAY = date(2026, 12, 25)
THU, MON, TUE = date(2026, 12, 24), date(2026, 12, 28), date(2026, 12, 29)


def row(day, prev="none", **rates):
    return {"day": day, "prev_day": prev, "rates": rates}


@pytest.mark.parametrize("value, decimals, expected", [
    ("1.005", 2, "1.01"),   # a float gives 1.00 here
    ("2.675", 2, "2.68"),   # and 2.67 here
    ("0.125", 2, "0.13"),   # half to even would give 0.12
    ("0.12499999999999999999", 2, "0.12"),
    ("0.5", 0, "1"), ("1.5", 0, "2"), ("2.5", 0, "3"),
    ("0", 2, "0.00"), ("0.004", 2, "0.00"), ("0.05", 2, "0.05"), ("999.995", 2, "1000.00"),
])
def test_rounds_half_up(value, decimals, expected):
    assert round_half_up(Fraction(value), decimals) == expected


def test_rounds_once_at_the_end():
    # 1 / 1.1 * 1.2155 is exactly 1.105. Rounding the cross rate first gives 1.10.
    assert convert(Fraction(1), "1.1", "1.2155", 2) == "1.11"


def test_a_very_long_amount_keeps_every_digit():
    amount = "999999999999999.9999999999"
    assert convert(parse_amount(amount), "1.0695", "1.0695", 10) == amount


def test_agrees_with_decimal_at_high_precision():
    rnd = random.Random(1)
    with localcontext(prec=80):
        for _ in range(2000):
            amount = f"{rnd.randrange(10**9)}.{rnd.randrange(10**4):04}"
            low, high = f"{rnd.randrange(1, 99999)}.{rnd.randrange(9999):04}", f"0.{rnd.randrange(1, 99999):05}"
            exact = Decimal(amount) * Decimal(low) / Decimal(high)
            assert convert(parse_amount(amount), high, low, 2) == str(exact.quantize(Decimal("0.01"), ROUND_HALF_UP))


def test_no_floats_in_the_functions():
    for path in (pathlib.Path(__file__).parent.parent / "functions").rglob("*.py"):
        assert not re.search(r"\bfloat\(|[^/]/ 1000", path.read_text()), path


@pytest.mark.parametrize("text", [None, "", "-1", "+1", "1,5", "1e3", "NaN", "1.", ".5", " 1", "1\n", "١", "1" * 16, "1.12345678901"])
def test_bad_amounts(text):
    with pytest.raises(ApiError) as error:
        parse_amount(text)
    assert error.value.status == 400


@pytest.mark.parametrize("text", ["2026-02-30", "2026-1-1", "20261224", "2026-12-26", "2026-W52-4", "", "x"])
def test_bad_dates(text):
    with pytest.raises(ApiError) as error:
        parse_day(text, TODAY)
    assert error.value.status == 400


@pytest.mark.parametrize("text", [None, "", "US", "USDX", "U$D", "ÜSD"])
def test_bad_currencies(text):
    with pytest.raises(ApiError):
        parse_currency(text, "from")


def test_currency_codes_become_upper_case():
    assert [parse_currency(c, "from") for c in ("usd", "Usd", "USD")] == ["USD"] * 3


def test_decimals():
    assert [parse_decimals(None, c) for c in ("USD", "JPY", "KRW", "ISK")] == [2, 0, 0, 0]
    assert parse_decimals("10", "JPY") == 10
    for text in ("11", "-1", "", "2.0"):
        with pytest.raises(ApiError):
            parse_decimals(text, "USD")


def test_a_weekend_uses_the_last_published_day_and_says_so():
    choice = choose_day(date(2026, 12, 26), row(THU), row(MON, "2026-12-24"))
    assert (choice["exact_date"], choice["final"], choice["days_before"]) == (False, True, 2)
    assert "2026-12-24" in choice["note"] and "2026-12-26" in choice["note"]


def test_after_the_newest_day_the_answer_is_not_final():
    choice = choose_day(date(2026, 12, 26), row(THU), None)
    assert (choice["exact_date"], choice["final"]) == (False, False)
    assert "will change" in choice["note"]


def test_a_day_we_failed_to_store_is_not_taken_for_a_holiday():
    for wanted in (date(2026, 12, 26), MON):
        with pytest.raises(ApiError) as error:
            choose_day(wanted, row(THU), row(TUE, "2026-12-28"))
        assert (error.value.status, error.value.code) == (503, "rates_missing")


def test_before_the_first_day():
    with pytest.raises(ApiError) as error:
        choose_day(date(2020, 1, 1), None, row(THU))
    assert error.value.status == 404


def test_a_currency_without_a_rate_that_day_is_refused():
    assert rate_of(row(THU, USD="1.1"), "EUR") == "1"
    with pytest.raises(ApiError) as error:
        rate_of(row(THU, USD="1.1"), "RUB")
    assert error.value.status == 404
