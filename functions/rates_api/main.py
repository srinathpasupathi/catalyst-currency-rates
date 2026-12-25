"""Advanced I/O function: converts amounts with the stored ECB reference rates."""
import json
import logging
from datetime import datetime, timezone

from flask import Request, Response

from convert import (ApiError, choose_day, convert, parse_amount, parse_currency, parse_day,
                     parse_decimals, rate_of)
from read_store import ReadStore, StoreError

logger = logging.getLogger()

# The job runs every day, also on weekends. After this many hours one run was missed.
STALE_AFTER_HOURS = 30
SOURCE = {
    "name": "European Central Bank (ECB), euro foreign exchange reference rates",
    "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html",
    "changes": "Amounts and rates between two non-euro currencies are calculated by this app. They are not ECB figures.",
    "use": "For information only. The ECB strongly discourages using these rates for transactions.",
}


def handler(request: Request):
    response = answer(request)
    # Read what is left of the body, also when the request is refused.
    # If a body stays unread, the caller can get the status without the JSON.
    while request.stream.read(64 * 1024):
        pass
    return response


def answer(request):
    path = request.path.rstrip("/")
    try:
        if path not in ROUTES:
            raise ApiError(404, "not_found", "Use /convert, /rates or /status")
        if request.method != "GET":
            raise ApiError(405, "method_not_allowed", "Use GET")
        return reply(200, ROUTES[path](request, utc_now()))
    except ApiError as error:
        return reply(error.status, {"error": error.code, "message": error.message})
    except StoreError as error:
        logger.error("rates_api: %s", error)
    except Exception as error:  # pylint: disable=broad-except
        # Only the type: an unexpected error could carry request headers.
        logger.error("rates_api: unexpected %s", type(error).__name__)
    return reply(503, {"error": "unavailable", "message": "The rates cannot be read right now"})


def utc_now():
    return datetime.now(timezone.utc)


def convert_route(request, now):
    args = request.args
    amount = parse_amount(args.get("amount"))
    source = parse_currency(args.get("from"), "from")
    target = parse_currency(args.get("to"), "to")
    decimals = parse_decimals(args.get("decimals"), target)
    store, row, answer = find_rates(request, now)
    euro_from, euro_to = rate_of(row, source), rate_of(row, target)
    return {
        "amount": args["amount"], "from": source, "to": target,
        "result": convert(amount, euro_from, euro_to, decimals),
        "rounding": f"half up to {decimals} decimals, once, after an exact calculation",
        **answer,
        "rates_per_euro": {source: euro_from, target: euro_to},
        "freshness": freshness(store, now), "source": SOURCE,
    }


def rates_route(request, now):
    store, row, answer = find_rates(request, now)
    return {**answer, "base": "EUR", "rates": row["rates"], "freshness": freshness(store, now), "source": SOURCE}


def status_route(request, now):
    store = ReadStore(request)
    row = store.newest()
    return {"newest_rate_date": row and str(row["day"]), "freshness": freshness(store, now), "source": SOURCE}


def find_rates(request, now):
    wanted = parse_day(request.args.get("date"), now.date())
    store = ReadStore(request)
    before = store.newest(wanted)
    if wanted is None:
        if before is None:
            raise ApiError(503, "no_rates_yet", "No rates are stored yet. Run fetch_rates first")
        wanted = before["day"]
    exact = before is not None and before["day"] == wanted
    choice = choose_day(wanted, before, None if exact else store.oldest_after(wanted))
    answer = {
        "date": str(wanted),
        "rate_date": str(before["day"]),
        "rate_age_days": (now.date() - before["day"]).days,
        **choice,
    }
    return store, before, answer


def freshness(store, now):
    """How long ago the ECB was last reached. Old rates are still served, and marked."""
    checked = store.last_checked_at()
    if checked is None:
        return {"last_checked_at": None, "hours_since_check": None, "stale": True}
    when = datetime.fromtimestamp(checked // 1000, timezone.utc)
    hours = max(0, int((now - when).total_seconds() // 3600))
    return {
        "last_checked_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hours_since_check": hours,
        "stale": hours >= STALE_AFTER_HOURS,
    }


ROUTES = {"/convert": convert_route, "/rates": rates_route, "/status": status_route}


def reply(status, body):
    return Response(json.dumps(body), status=status, mimetype="application/json",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
