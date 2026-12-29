"""Five-field UTC cron parsing and next-fire calculation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

MINUTE, HOUR, DOM, MONTH, DOW = "minute", "hour", "dom", "month", "dow"


def _field(text, lo, hi, name):
    if not isinstance(text, str) or not text:
        raise ValueError("empty %s field" % name)
    values = set()
    for part in text.split(","):
        if not part:
            raise ValueError("empty item in %s field" % name)
        step = 1
        base = part
        if "/" in part:
            base, raw_step = part.split("/", 1)
            if not raw_step.isdigit() or int(raw_step) <= 0:
                raise ValueError("bad step in %s field" % name)
            step = int(raw_step)
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            raw_start, raw_end = base.split("-", 1)
            if not raw_start.isdigit() or not raw_end.isdigit():
                raise ValueError("bad range in %s field" % name)
            start, end = int(raw_start), int(raw_end)
            if start > end:
                raise ValueError("reversed range in %s field" % name)
        else:
            if not base.isdigit():
                raise ValueError("bad value in %s field" % name)
            start = int(base)
            end = hi if "/" in part else start
        if start < lo or end > hi:
            raise ValueError("%s field out of range" % name)
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError("empty %s field" % name)
    return sorted(values)


def parse_cron(expr):
    """Return the five allowed-value lists for a cron expression."""
    if not isinstance(expr, str):
        raise ValueError("cron must be a string")
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("cron must have five fields")
    return (
        _field(parts[0], 0, 59, MINUTE),
        _field(parts[1], 0, 23, HOUR),
        _field(parts[2], 1, 31, DOM),
        _field(parts[3], 1, 12, MONTH),
        _field(parts[4], 0, 6, DOW),
    )


def validate_cron(expr):
    parse_cron(expr)
    return True


def _fires_on_day(day, minutes, hours, doms, months, dows):
    return (
        day.month in months
        and day.day in doms
        and day.weekday() in dows
    )


def _day_timestamp(day, hour, minute):
    return int(
        datetime(
            day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc
        ).timestamp()
    )


def cron_next(expr, after):
    """Return the smallest matching UTC minute strictly later than *after*."""
    minutes, hours, doms, months, dows = parse_cron(expr)
    if not isinstance(after, int) or isinstance(after, bool):
        raise ValueError("after must be an integer timestamp")
    start = (int(after) // 60 + 1) * 60
    day = datetime.fromtimestamp(start, tz=timezone.utc).date()
    for offset in range(0, 366 * 5 + 1):
        current = day + timedelta(days=offset)
        if _fires_on_day(current, minutes, hours, doms, months, dows):
            for hour in hours:
                for minute in minutes:
                    ts = _day_timestamp(current, hour, minute)
                    if ts >= start:
                        return ts
    raise ValueError("no cron fire within five years")
