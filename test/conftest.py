import importlib.util
import pathlib
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler

import pytest
from flask import Request
from werkzeug.test import EnvironBuilder
from zcatalyst_sdk import _http_client

import ecb
from fake_catalyst import HEADERS, FakeCatalyst

FUNCTIONS = pathlib.Path(__file__).parent.parent / "functions"


def load(function):
    """Both functions have a main.py, so load them under their own names."""
    spec = importlib.util.spec_from_file_location(function, FUNCTIONS / function / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ecb_file(days):
    """days: {"2026-12-24": {"USD": "1.0695"}}. Newest first and with namespaces, like the real one."""
    cubes = "".join(
        f'<Cube time="{day}">' + "".join(f'<Cube currency="{c}" rate="{r}"/>' for c, r in days[day].items())
        + "</Cube>" for day in sorted(days, reverse=True))
    return ('<?xml version="1.0" encoding="UTF-8"?><gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
            f'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube>{cubes}</Cube></gesmes:Envelope>').encode()


class Context:
    def __init__(self, headers=None):
        self.headers = HEADERS if headers is None else headers
        self.closed = []

    def close_with_success(self):
        self.closed.append("success")

    def close_with_failure(self):
        self.closed.append("failure")


class JobRequest:
    def __init__(self, params):
        self.params = params

    def get_all_job_params(self):
        return self.params


class Service:
    """The two real functions, the real SDK, a fake Catalyst and a fake ECB."""

    def __init__(self, catalyst, source, monkeypatch):
        self.catalyst, self.source = catalyst, source
        self.api, self.job = load("rates_api"), load("fetch_rates")
        self._patch = monkeypatch
        self.at("2026-12-28T18:00:00")

    @property
    def days(self):
        return {row["rate_day"]: row for row in self.catalyst.tables["RateDays"]}

    def run(self, **params):
        context = Context()
        self.job.handler(JobRequest(params), context)
        assert len(context.closed) == 1
        return context.closed[0]

    def at(self, text):
        """The time that both functions see, in UTC."""
        now = datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        self._patch.setattr(self.api, "utc_now", lambda: now)
        self._patch.setattr(self.job, "utc_today", now.date)

    def get(self, path, method="GET", headers=None, **args):
        environ = EnvironBuilder(path=path, method=method, query_string=args,
                                 headers=HEADERS if headers is None else headers).get_environ()
        answer = self.api.handler(Request(environ))
        return answer.status_code, answer.get_json()


@pytest.fixture
def source(monkeypatch):
    """A fake ECB. Set .body to bytes, or .status to something else than 200."""
    class Ecb(FakeCatalyst):
        body, status, asked = b"", 200, ()

    server = Ecb()

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            server.asked = (*server.asked, self.path)
            self.send_response(server.status)
            self.send_header("Content-Length", str(len(server.body)))
            self.end_headers()
            self.wfile.write(server.body)

        def log_message(self, *_args):
            pass

    server.RequestHandlerClass = Answer
    monkeypatch.setattr(ecb, "BASE_URL", server.url + "/")
    yield server
    server.stop()


@pytest.fixture
def service(monkeypatch, source):
    catalyst = FakeCatalyst()
    monkeypatch.setattr(_http_client, "APP_DOMAIN", catalyst.url)
    yield Service(catalyst, source, monkeypatch)
    catalyst.stop()


def together(count, action):
    threads = [threading.Thread(target=action) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
