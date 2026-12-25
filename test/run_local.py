"""Try both functions without Catalyst: python test/run_local.py

Downloads the real rates of the last 90 days from the ECB, keeps them in memory and
serves the API on http://127.0.0.1:9000. The data is gone when you stop it.
"""
import logging
import pathlib
import sys

for folder in ("rates_api", "fetch_rates"):
    sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "functions" / folder))

from werkzeug.serving import run_simple  # noqa: E402
from flask import Request  # noqa: E402
from zcatalyst_sdk import _http_client  # noqa: E402

from conftest import Context, JobRequest, load  # noqa: E402
from fake_catalyst import HEADERS, FakeCatalyst  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
_http_client.APP_DOMAIN = FakeCatalyst().url
load("fetch_rates").handler(JobRequest(dict(arg.split("=", 1) for arg in sys.argv[1:])), Context())
api = load("rates_api")


def app(environ, start_response):
    environ.update({f"HTTP_{name.upper().replace('-', '_')}": value for name, value in HEADERS.items()})
    return api.handler(Request(environ))(environ, start_response)


run_simple("127.0.0.1", 9000, app)
