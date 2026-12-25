"""A small local copy of the Data Store endpoints that the real SDK calls.

It knows only the queries of this repo and fails on anything else. Whole numbers come
back as strings, at most 300 rows are returned, and unique columns are enforced.
It is not Catalyst. A pass here says nothing about the live service.
"""
import json
import re
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UNIQUE = {"RateDays": ["rate_day"], "RateStatus": ["status_key"]}
COLUMNS = {
    "RateDays": {"rate_day": 10, "day_no": None, "prev_day": 10, "rates_json": 10_000},
    "RateStatus": {"status_key": 20, "last_ok_at": None},
}
SELECT = re.compile(
    r"SELECT (?P<columns>[\w, ]+) FROM (?P<table>\w+)"
    r"(?: WHERE (?P<column>\w+) (?P<operator>=|<=|>) (?:'(?P<text>[^']*)'|(?P<number>\d+)))?"
    r"(?: ORDER BY (?P<order>\w+) (?P<way>ASC|DESC))? LIMIT (?P<limit>\d+)")
UPDATE = re.compile(r"UPDATE RateStatus SET last_ok_at = (\d+) WHERE status_key = 'ecb'")

# What Catalyst adds to a request. The SDK reads the project and the token from it.
HEADERS = {
    "X-ZC-ProjectId": "123", "X-ZC-Project-Key": "456", "X-ZC-Project-Domain": "example.invalid",
    "X-ZC-Environment": "Development", "X-ZC-Admin-Cred-Type": "token",
    "X-ZC-Admin-Cred-Token": "admin-token", "X-ZC-User-Cred-Type": "token",
    "X-ZC-User-Cred-Token": "user-token", "X-ZC-User-Type": "user",
}


class FakeCatalyst(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.tables = {name: [] for name in UNIQUE}
        self.requests = []
        self.before = lambda kind: None  # a test can return an (status, code) error here, or wait
        self.lock = threading.Lock()
        self.next_id = 5_000_000_000_001
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=lambda: self.serve_forever(0.01), daemon=True).start()

    def server_bind(self):
        # HTTPServer looks up the host name here, which can take many seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def stop(self):
        self.shutdown()
        self.server_close()

    def query(self, zcql):
        update = UPDATE.fullmatch(zcql)
        if update:
            for row in self.tables["RateStatus"]:
                row["last_ok_at"] = int(update[1])
            return [{"RateStatus": shown(row)} for row in self.tables["RateStatus"]]
        match = SELECT.fullmatch(zcql)
        assert match, f"unexpected ZCQL: {zcql}"
        assert int(match["limit"]) <= 300, "ZCQL CANNOT HAVE MORE THAN 300 ROWS in LIMIT"
        rows = list(self.tables[match["table"]])
        if match["column"]:
            wanted = match["text"] if match["number"] is None else int(match["number"])
            # = ignores upper and lower case in ZCQL. A unique column does not, see insert().
            compare = {"=": lambda a: str(a).lower() == str(wanted).lower(), "<=": lambda a: a <= wanted, ">": lambda a: a > wanted}
            rows = [row for row in rows if compare[match["operator"]](row[match["column"]])]
        if match["order"]:
            rows.sort(key=lambda row: row[match["order"]], reverse=match["way"] == "DESC")
        columns = match["columns"].split(", ")
        return [{match["table"]: {column: shown(row)[column] for column in columns}}
                for row in rows[:int(match["limit"])]]

    def insert(self, table, rows):
        for row in rows:
            check(table, row)
            assert row.keys() == COLUMNS[table].keys()
        with self.lock:
            for column in UNIQUE[table]:
                values = [row[column] for row in self.tables[table] + rows]
                if len(set(values)) < len(values):
                    return None
            for row in rows:
                self.tables[table].append({**row, "ROWID": self.next_id})
                self.next_id += 1
        return [shown(row) for row in self.tables[table][-len(rows):]]

    def update(self, table, rows):
        for row in rows:
            row_id = row.pop("ROWID")
            check(table, row)
            next(r for r in self.tables[table] if str(r["ROWID"]) == row_id).update(row)
        return rows


def shown(row):
    return {key: str(value) for key, value in row.items()}


def check(table, row):
    for key, value in row.items():
        size = COLUMNS[table][key]
        assert isinstance(value, int) if size is None else len(value) <= size, f"{key}: {value!r}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _handle(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        table = re.fullmatch(r"/baas/v1/project/123/table/(\w+)/row", self.path)
        kind = body["query"].split()[0] if self.path.endswith("/query") else f"{self.command} {table[1]}"
        self.server.requests.append((kind, body, dict(self.headers)))
        refused = self.server.before(kind)
        if refused:
            return self._send(refused[0], {"error_code": refused[1], "message": "refused by the test"})
        if self.headers["Authorization"] != "Zoho-oauthtoken admin-token":
            return self._send(401, {"error_code": "INVALID_TOKEN", "message": "wrong credential"})
        try:
            if table:
                data = (self.server.insert if self.command == "POST" else self.server.update)(table[1], body)
            else:
                data = self.server.query(body["query"])
        except AssertionError as error:
            return self._send(400, {"error_code": "FAKE_REFUSED", "message": str(error)})
        if data is None:
            return self._send(409, {"error_code": "DUPLICATE_VALUE", "message": "duplicate"})
        self._send(200, data)

    do_POST = do_PATCH = _handle

    def _send(self, status, data):
        text = json.dumps({"data": data}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)
