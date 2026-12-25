"""Decides what to write. No Catalyst imports."""
from ecb import FIRST, SourceError


def sync(store, days, start=None):
    """Bring RateDays in line with the file. Safe to repeat and safe to stop half way."""
    if start:
        days = {day: value for day, value in days.items() if day >= start}
        if not days:
            raise SourceError(f"the file has no rates from {start} on")
    stored = store.days_from(min(days))
    if stored and max(stored) > max(days):
        # An old copy of the file, for example from a cache. Do not count it as a good check.
        raise SourceError(f"the file ends on {max(days)}, but {max(stored)} is already stored")

    new, changed = [], []
    for day in sorted(days, reverse=True):  # newest first, those are asked for most
        value, old = days[day], stored.get(day)
        if old is None:
            new.append((day, value))
            continue
        # The first day of the file does not know its predecessor. Keep what we know.
        previous = old["prev_day"] if value["prev_day"] == FIRST else value["prev_day"]
        if value["rates"] != old["rates"] or previous != old["prev_day"]:
            changed.append((old["row_id"], {"rates": value["rates"], "prev_day": previous}))
    store.insert_days(new)
    store.update_days(changed)
    return {"newest": max(days), "added": len(new), "changed": len(changed)}
