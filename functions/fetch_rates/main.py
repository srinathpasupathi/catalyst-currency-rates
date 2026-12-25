"""Job function: stores the ECB euro reference rates."""
import logging
import re
import time
from datetime import date, datetime, timezone

import ecb
from sync import sync
from write_store import StoreError, WriteStore

logger = logging.getLogger()


def handler(job_request, context):
    try:
        start = start_param(job_request.get_all_job_params())
        days = ecb.parse(ecb.download(full=start is not None), utc_today())
        store = WriteStore(context)
        result = sync(store, days, start)
        # Last, so "checked" always means that the rates of that check are stored.
        store.save_check(int(time.time() * 1000))
        logger.info("fetch_rates: newest %(newest)s, %(added)d added, %(changed)d changed", result)
    except (ecb.SourceError, StoreError, ValueError) as error:
        # Nothing stored is removed, so the API keeps answering with the last good rates.
        logger.error("fetch_rates stopped: %s", error)
        context.close_with_failure()
    except Exception as error:  # pylint: disable=broad-except
        # Only the type: an unexpected error could carry request headers.
        logger.error("fetch_rates stopped: unexpected %s", type(error).__name__)
        context.close_with_failure()
    else:
        context.close_with_success()


def utc_today():
    return datetime.now(timezone.utc).date()


def start_param(params):
    """The optional job parameter `from`. With it, the full history is read from that day on."""
    text = (params or {}).get("from")
    if not text:
        return None
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            raise ValueError
        return date.fromisoformat(text).isoformat()
    except (TypeError, ValueError):
        raise ValueError("the parameter `from` must be a real date like 2020-01-01") from None
