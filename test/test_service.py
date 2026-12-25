"""Both real functions with the real SDK, against a fake Catalyst and a fake ECB."""
import importlib
import io
import threading
import time
from datetime import date, timedelta

import pytest
from flask import Request
from werkzeug.test import EnvironBuilder
from zcatalyst_sdk.exceptions import CatalystCredentialError

from conftest import Context, JobRequest, ecb_file, together

WEEK = {
    "2026-12-22": {"USD": "1.0700", "JPY": "173.00"},
    "2026-12-23": {"USD": "1.0650", "JPY": "173.10"},
    "2026-12-24": {"USD": "1.0695", "JPY": "173.21"},
    "2026-12-28": {"USD": "1.0710", "JPY": "174.00"},
}


def until(day):
    return {key: value for key, value in WEEK.items() if key <= day}


@pytest.fixture
def filled(service):
    service.source.body = ecb_file(WEEK)
    assert service.run() == "success"
    return service


def test_convert(filled):
    status, body = filled.get("/convert", amount="100", **{"from": "usd", "to": "JPY"}, date="2026-12-24")
    assert status == 200
    # 100 / 1.0695 * 173.21 = 16195.418...
    assert (body["result"], body["rate_date"], body["exact_date"]) == ("16195", "2026-12-24", True)
    assert body["rates_per_euro"] == {"USD": "1.0695", "JPY": "173.21"}
    assert "half up" in body["rounding"]
    assert "European Central Bank" in body["source"]["name"] and "calculated by this app" in body["source"]["changes"]


def test_a_holiday_says_which_day_was_used(filled):
    status, body = filled.get("/convert", amount="1", **{"from": "EUR", "to": "USD"}, date="2026-12-25", decimals="4")
    assert (status, body["result"]) == (200, "1.0695")
    assert (body["date"], body["rate_date"], body["exact_date"], body["final"]) == ("2026-12-25", "2026-12-24", False, True)
    assert "2026-12-24" in body["note"]


def test_without_a_date_the_newest_day_is_used(filled):
    filled.at("2026-12-30T09:00:00")
    body = filled.get("/rates")[1]
    assert (body["rate_date"], body["rate_age_days"], body["rates"]["USD"]) == ("2026-12-28", 2, "1.0710")


def test_today_before_publication_is_not_final(filled):
    filled.at("2026-12-29T08:00:00")
    body = filled.get("/rates", date="2026-12-29")[1]
    assert (body["rate_date"], body["exact_date"], body["final"]) == ("2026-12-28", False, False)


def test_source_down_keeps_the_last_rates_and_shows_their_age(filled):
    checked = filled.catalyst.tables["RateStatus"][0]["last_ok_at"]
    before = dict(filled.days)
    filled.source.status = 503
    assert filled.run() == "failure"
    assert filled.days == before
    assert filled.catalyst.tables["RateStatus"][0]["last_ok_at"] == checked

    filled.catalyst.tables["RateStatus"][0]["last_ok_at"] = 1798480800000  # 2026-12-28 18:00 UTC
    filled.at("2026-12-29T23:59:00")
    assert filled.get("/status")[1]["freshness"] == {
        "last_checked_at": "2026-12-28T18:00:00Z", "hours_since_check": 29, "stale": False}
    filled.at("2027-01-02T18:00:00")
    status, body = filled.get("/convert", amount="1", **{"from": "EUR", "to": "USD"})
    assert (status, body["result"], body["rate_age_days"]) == (200, "1.07", 5)
    assert (body["freshness"]["hours_since_check"], body["freshness"]["stale"]) == (120, True)


def test_a_missed_run_heals_with_the_next_one(service):
    service.source.body = ecb_file(until("2026-12-22"))
    service.run()
    service.source.body = ecb_file(WEEK)
    assert service.run() == "success"
    assert sorted(service.days) == sorted(WEEK)
    assert service.days["2026-12-28"]["prev_day"] == "2026-12-24"


def test_a_long_outage_leaves_a_hole_that_is_reported_until_it_is_filled(service):
    service.source.body = ecb_file(until("2026-12-22"))
    service.run()
    service.source.body = ecb_file({"2026-12-28": WEEK["2026-12-28"]})  # the file starts later now
    service.run()
    assert service.get("/rates", date="2026-12-24")[0] == 503
    assert service.get("/rates", date="2026-12-24")[1]["error"] == "rates_missing"
    service.source.body = ecb_file(WEEK)
    assert service.run(**{"from": "2026-12-01"}) == "success"
    assert service.source.asked[-1] == "/eurofxref-hist.xml"
    assert service.get("/rates", date="2026-12-25")[1]["rate_date"] == "2026-12-24"


def test_repeating_a_run_changes_nothing(filled):
    before = [dict(row) for row in filled.catalyst.tables["RateDays"]]
    filled.catalyst.requests.clear()
    assert filled.run() == "success"
    assert filled.catalyst.tables["RateDays"] == before
    assert [kind for kind, *_ in filled.catalyst.requests] == ["SELECT", "UPDATE"]


def test_a_short_file_does_not_cut_the_link_to_the_day_before(filled):
    filled.source.body = ecb_file({"2026-12-24": WEEK["2026-12-24"], "2026-12-28": WEEK["2026-12-28"]})
    assert filled.run() == "success"
    assert filled.days["2026-12-24"]["prev_day"] == "2026-12-23"


def test_a_corrected_rate_replaces_the_old_one(filled):
    filled.source.body = ecb_file({**WEEK, "2026-12-23": {"USD": "1.0660", "JPY": "173.10"}})
    assert filled.run() == "success"
    assert filled.get("/rates", date="2026-12-23")[1]["rates"]["USD"] == "1.0660"
    assert len(filled.days) == 4


def test_an_older_copy_of_the_file_is_not_a_good_check(filled):
    filled.catalyst.tables["RateStatus"][0]["last_ok_at"] = 5
    filled.source.body = ecb_file({**until("2026-12-24"), "2026-12-24": {"USD": "9"}})
    assert filled.run() == "failure"
    assert filled.catalyst.tables["RateStatus"][0]["last_ok_at"] == 5
    assert '"1.0695"' in filled.days["2026-12-24"]["rates_json"]


def test_overlapping_runs_store_every_day_once(service):
    service.source.body = ecb_file(WEEK)
    barrier = threading.Barrier(5)
    batches = []

    def hold_the_first_five(kind):
        # All five runs have read the empty table before the first of them writes.
        if kind == "POST RateDays":
            batches.append(kind)
            if len(batches) <= 5:
                barrier.wait(10)

    service.catalyst.before = hold_the_first_five
    contexts = [Context() for _ in range(5)]
    free = list(contexts)
    together(5, lambda: service.job.handler(JobRequest(None), free.pop()))
    assert [context.closed for context in contexts] == [["success"]] * 5
    assert len(service.catalyst.tables["RateDays"]) == 4
    assert len(service.catalyst.tables["RateStatus"]) == 1


def test_a_run_that_stops_half_way_is_finished_by_the_next(service):
    first = date(2024, 1, 1)
    many = {str(first + timedelta(days=n)): {"USD": "1.1"} for n in range(750)}
    service.source.body = ecb_file(many)
    batches = []

    def fail_third(kind):
        if kind == "POST RateDays":
            batches.append(kind)
            if len(batches) == 3:
                return 429, "TOO_MANY_REQUESTS"
        return None

    service.catalyst.before = fail_third
    assert service.run() == "failure"
    assert len(service.days) == 200
    assert service.catalyst.tables["RateStatus"] == []
    service.catalyst.before = lambda kind: None
    assert service.run() == "success"
    assert len(service.days) == 750  # also reads past the first page of 300 rows
    service.catalyst.requests.clear()
    service.run()
    assert [kind for kind, *_ in service.catalyst.requests] == ["SELECT"] * 3 + ["UPDATE"]


def test_the_from_parameter(service):
    service.source.body = ecb_file(WEEK)
    assert service.run(**{"from": "2026-12-23"}) == "success"
    assert sorted(service.days) == ["2026-12-23", "2026-12-24", "2026-12-28"]
    for bad in ("2026-2-1", "2026-02-30", "x", "2026-12-29"):
        assert service.run(**{"from": bad}) == "failure"


def test_bad_requests_never_reach_data_store(filled):
    filled.catalyst.requests.clear()
    good = {"amount": "1", "from": "USD", "to": "EUR"}
    for change in ({"amount": "-1"}, {"from": "U'S"}, {"to": ""}, {"date": "2026-12-24' OR 1=1"}, {"date": "2027-01-01"}, {"decimals": "99"}):
        assert filled.get("/convert", **{**good, **change})[0] == 400, change
    assert filled.get("/other")[0] == 404
    assert filled.get("/convert", method="POST")[0] == 405
    assert filled.catalyst.requests == []


@pytest.mark.parametrize("method, path, status", [
    ("POST", "/convert", 405), ("DELETE", "/rates", 405), ("POST", "/other", 404)])
def test_the_body_is_read_before_a_refusal(filled, method, path, status):
    # Otherwise the caller can get an answer without its JSON.
    body = io.BytesIO(b"x" * 100_000)
    environ = EnvironBuilder(path=path, method=method, input_stream=body, content_length=100_000).get_environ()
    assert filled.api.handler(Request(environ)).status_code == status
    assert body.tell() == 100_000


def test_other_refusals(filled, service):
    assert filled.get("/rates", date="2020-01-01")[0] == 404
    assert filled.get("/convert", amount="1", **{"from": "RUB", "to": "EUR"})[1]["error"] == "currency_not_published"
    service.catalyst.tables["RateDays"].clear()
    assert service.get("/rates")[1]["error"] == "no_rates_yet"


def test_data_store_down_gives_503_and_the_log_has_no_secrets(filled, caplog):
    filled.catalyst.before = lambda kind: (400, "BROKEN")
    assert filled.get("/rates")[0] == 503
    assert filled.run() == "failure"
    assert filled.get("/rates", headers={"X-Secret": "keep-me-out"})[0] == 503
    assert "BROKEN" in caplog.text
    for secret in ("admin-token", "keep-me-out"):
        assert secret not in caplog.text


def test_every_call_uses_the_admin_scope(filled):
    filled.get("/rates")
    assert {sent["Authorization"] for *_, sent in filled.catalyst.requests} == {"Zoho-oauthtoken admin-token"}


def test_last_checked_is_now(filled):
    assert abs(filled.catalyst.tables["RateStatus"][0]["last_ok_at"] / 1000 - time.time()) < 60


@pytest.mark.parametrize("module", ["read_store", "write_store"])
def test_the_log_text_leaves_out_the_value_of_an_sdk_error(module):
    # When a token request fails, the SDK puts the whole reply in `value`.
    error = CatalystCredentialError("AUTHENTICATION_FAILURE", "no token", "secret-reply")
    assert "secret-reply" in str(error)
    assert importlib.import_module(module).describe(error) == "AUTHENTICATION_FAILURE (status None)"
