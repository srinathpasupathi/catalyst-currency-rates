from datetime import date

import pytest

import ecb
from conftest import ecb_file

TODAY = date(2026, 12, 25)


def test_reads_rates_as_strings_and_links_the_days():
    days = ecb.parse(ecb_file({"2026-12-24": {"USD": "1.0695", "SEK": "11.2380"}, "2026-12-23": {"USD": "1.07"}}), TODAY)
    assert days == {
        "2026-12-23": {"rates": {"USD": "1.07"}, "prev_day": "none"},
        "2026-12-24": {"rates": {"USD": "1.0695", "SEK": "11.2380"}, "prev_day": "2026-12-23"},
    }


@pytest.mark.parametrize("days", [
    {},
    {"2026-12-24": {"USD": "0"}}, {"2026-12-24": {"USD": "0.000"}}, {"2026-12-24": {"USD": "-1"}},
    {"2026-12-24": {"USD": "1,07"}}, {"2026-12-24": {"USD": "NaN"}}, {"2026-12-24": {"USD": ""}},
    {"2026-12-24": {"usd": "1.07"}}, {"2026-12-24": {"SEK": "11.2"}}, {"2026-12-24": {}},
    {"2026-12-24": {"USD": "1.07"}, "2026-13-01": {"USD": "1.07"}},
    {"2027-01-04": {"USD": "1.07"}},  # in the future
])
def test_one_bad_value_refuses_the_whole_file(days):
    with pytest.raises(ecb.SourceError):
        ecb.parse(ecb_file(days), TODAY)


def test_broken_files():
    good = ecb_file({"2026-12-24": {"USD": "1.07"}})
    twice = good.replace(b"</Cube></gesmes", b'<Cube time="2026-12-24"><Cube currency="USD" rate="1"/></Cube></Cube></gesmes')
    for body in (b"", b"<html>", good[:-20], twice, good.replace(b"<gesmes", b"<!DOCTYPE x><gesmes", 1)):
        with pytest.raises(ecb.SourceError):
            ecb.parse(body, TODAY)


def test_download_problems(source, monkeypatch):
    for status in (301, 404, 500):
        source.status = status
        with pytest.raises(ecb.SourceError, match=str(status)):
            ecb.download()
    source.status, source.body = 200, b"x" * 1000
    assert len(ecb.download()) == 1000
    monkeypatch.setattr(ecb, "MAX_BYTES", 999)
    with pytest.raises(ecb.SourceError, match="larger"):
        ecb.download()
    monkeypatch.setattr(ecb, "BASE_URL", "http://127.0.0.1:1/")
    with pytest.raises(ecb.SourceError, match="reached"):
        ecb.download()
